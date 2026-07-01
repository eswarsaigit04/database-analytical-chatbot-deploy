"""
pipeline/metadata_pipeline.py
==============================
Orchestrates the full 5-step metadata pipeline for a user-registered database.

Pipeline steps:
  1. Schema extraction   (SchemaExtractor)
  2. LLM descriptions    (description_generator.generate_descriptions)
  3. Vector indexing     (VectorStore.index_schemas)
  4. Registry status update (DBRegistry.update_sync_status)

Also provides smart_sync() — diffing live schema vs. indexed schema
and re-indexing only the tables that changed or were added.

Runs in a background thread so API calls return immediately.
"""

import json
import traceback
from typing import Dict, List
from datetime import datetime

from utils.logger import logger
from pipeline.db_registry import DBRegistry
from pipeline.extractor import SchemaExtractor
from pipeline.description_generator import generate_descriptions
from pipeline.entity_detector import detect_entities
from pipeline.discovery import fetch_tables_in_schema
from services.vector_store import VectorStore
from services.schema_config_builder import write_cleaning_config


# ---------------------------------------------------------------------------
# In-memory sync status store — keyed by db_id
# ---------------------------------------------------------------------------

_sync_status: Dict[str, Dict] = {}


def get_sync_status(db_id: str) -> Dict:
    """
    Returns the current pipeline status for a db_id.

    First checks the in-memory `_sync_status` map (which has step-level detail
    for active syncs). Falls back to the persisted `status` column in
    `registered_databases` so the UI still gets a meaningful answer after a
    server restart.
    """
    if db_id in _sync_status:
        return _sync_status[db_id]

    if db_id.startswith("local-"):
        return {
            "db_id": db_id,
            "status": "unknown",
            "step": None,
            "message": "Local storage sync status unknown in memory.",
            "started_at": None,
            "finished_at": None,
            "error": None,
        }

    try:
        cfg = DBRegistry().get_db_config(db_id)
        if cfg and cfg.get("status"):
            return {
                "db_id":       db_id,
                "status":      cfg["status"],
                "step":        "complete" if cfg["status"] == "synced" else cfg["status"],
                "message":     f"Persisted status: {cfg['status']}",
                "started_at":  None,
                "finished_at": str(cfg.get("last_synced_at")) if cfg.get("last_synced_at") else None,
                "error":       None,
            }
    except Exception as e:
        logger.warning(f"get_sync_status fallback failed for db_id='{db_id}' — {e}")

    return {
        "db_id": db_id,
        "status": "unknown",
        "step": None,
        "message": "No sync has been started for this database.",
        "started_at": None,
        "finished_at": None,
        "error": None,
    }


def _update_status(db_id: str, status: str, step: str, message: str = "") -> None:
    _sync_status[db_id] = {
        "db_id":       db_id,
        "status":      status,
        "step":        step,
        "message":     message,
        "started_at":  _sync_status.get(db_id, {}).get("started_at"),
        "finished_at": None,
        "error":       None,
    }
    logger.info(f"MetadataPipeline [{db_id}]: [{status}] {step} — {message}")


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

class MetadataPipeline:
    """
    Runs the full metadata pipeline or smart sync for a registered database.
    Designed to be called in a background thread.
    """

    def __init__(self, registry=None, vector_store=None):
        self.registry     = registry     or DBRegistry()
        self.vector_store = vector_store or VectorStore()

    # -----------------------------------------------------------------------
    # Full pipeline
    # -----------------------------------------------------------------------

    def run(
        self,
        db_id: str,
        org_id: str,
        db_type: str,
        schema_name: str,
        user_id: str = "",
    ) -> None:
        """
        Full pipeline: Extract → Describe → Index → Mark synced.

        Args:
            db_id:       Registered database identifier.
            org_id:      Organization identifier.
            db_type:     "postgresql" | "mysql" | "sqlite"
            schema_name: The schema/namespace to extract.
        """
        _sync_status[db_id] = {
            "db_id":       db_id,
            "status":      "syncing",
            "step":        "starting",
            "message":     "Pipeline starting...",
            "started_at":  datetime.utcnow().isoformat(),
            "finished_at": None,
            "error":       None,
        }

        try:
            # ------------------------------------------------------------------
            # Step 1: Schema extraction
            # ------------------------------------------------------------------
            _update_status(db_id, "syncing", "extracting_schema",
                           f"Extracting schema from '{schema_name}'...")
            self.registry.update_sync_status(db_id, "syncing")

            extractor = SchemaExtractor(db_id=db_id, db_type=db_type, org_id=org_id)
            raw_tables = extractor.extract_full_metadata(schema_name=schema_name)

            if not raw_tables:
                raise ValueError(
                    f"No tables found in schema '{schema_name}'. "
                    "Check schema name and DB permissions."
                )

            _update_status(db_id, "syncing", "extracting_schema",
                           f"Extracted {len(raw_tables)} tables.")

            # ------------------------------------------------------------------
            # Step 2: LLM description generation
            # ------------------------------------------------------------------
            _update_status(db_id, "syncing", "generating_descriptions",
                           f"Generating LLM descriptions for {len(raw_tables)} tables...")

            enriched_tables = generate_descriptions(
                tables=raw_tables,
                org_id=org_id,
                db_id=db_id,
            )

            _update_status(db_id, "syncing", "generating_descriptions",
                           "Descriptions generated.")

            # ------------------------------------------------------------------
            # Step 2.5: LLM entity detection
            # ------------------------------------------------------------------
            _update_status(db_id, "syncing", "detecting_entities",
                           f"Detecting column entities/identifiers for {len(enriched_tables)} tables...")

            enriched_tables = detect_entities(
                tables=enriched_tables,
                org_id=org_id,
                db_id=db_id,
            )

            _update_status(db_id, "syncing", "detecting_entities",
                           "Entities/identifiers detected.")

            # ------------------------------------------------------------------
            # Step 3: Vector indexing
            # ------------------------------------------------------------------
            _update_status(db_id, "syncing", "indexing",
                           f"Indexing {len(enriched_tables)} tables into vector store...")

            self.vector_store.index_schemas(
                enriched_tables,
                org_id=org_id,
                db_id=db_id,
            )

            # ------------------------------------------------------------------
            # Step 4: Mark as synced
            # ------------------------------------------------------------------
            self.registry.update_sync_status(db_id, "synced")

            # ------------------------------------------------------------------
            # Step 5: Write schema-informed cleaning config (non-fatal)
            # ------------------------------------------------------------------
            try:
                write_cleaning_config(enriched_tables, org_id, db_id)
            except Exception as _e:
                logger.warning(
                    f"MetadataPipeline [{db_id}]: cleaning config write failed (non-fatal): {_e}"
                )

            _sync_status[db_id].update({
                "status":      "synced",
                "step":        "complete",
                "message":     f"Successfully indexed {len(enriched_tables)} tables.",
                "finished_at": datetime.utcnow().isoformat(),
            })
            logger.info(
                f"MetadataPipeline [{db_id}]: Pipeline complete. "
                f"{len(enriched_tables)} tables indexed."
            )

            if user_id:
                try:
                    db_cfg = self.registry.get_db_config(db_id) or {}
                    db_name = db_cfg.get("display_name") or db_id
                    from api.routes.notifications.store import create_notification
                    create_notification(
                        org_id=org_id,
                        user_id=user_id,
                        type="sync_completed",
                        message=f'Database "{db_name}" synced successfully.',
                        metadata={"db_id": db_id, "db_name": db_name, "status": "success"},
                    )
                except Exception as _ne:
                    logger.warning(f"sync notification failed (non-fatal): {_ne}")

        except Exception as e:
            error_msg = str(e)
            logger.error(f"MetadataPipeline [{db_id}]: Pipeline FAILED — {error_msg}")
            logger.error(traceback.format_exc())
            self.registry.update_sync_status(db_id, "error")
            _sync_status[db_id].update({
                "status":      "error",
                "step":        "failed",
                "message":     error_msg,
                "finished_at": datetime.utcnow().isoformat(),
                "error":       error_msg,
            })

            if user_id:
                try:
                    db_cfg = self.registry.get_db_config(db_id) or {}
                    db_name = db_cfg.get("display_name") or db_id
                    from api.routes.notifications.store import create_notification
                    create_notification(
                        org_id=org_id,
                        user_id=user_id,
                        type="sync_completed",
                        message=f'Database "{db_name}" sync failed.',
                        metadata={"db_id": db_id, "db_name": db_name, "status": "failed"},
                    )
                except Exception as _ne:
                    logger.warning(f"sync error notification failed (non-fatal): {_ne}")

        finally:
            try:
                from pipeline.connection_manager import close_pool
                close_pool(db_id, evict_registry=False)
            except Exception as e:
                logger.warning(f"MetadataPipeline: Failed to close pool after run: {e}")

    # -----------------------------------------------------------------------
    # Smart sync — only re-index changed/new tables
    # -----------------------------------------------------------------------

    def smart_sync(
        self,
        db_id: str,
        org_id: str,
        db_type: str,
        schema_name: str,
        user_id: str = "",
    ) -> None:
        """
        Schema-drift detection sync. Fetches live schema and compares against
        what's currently indexed; only processes tables that are new or changed.
        If no structural schema changes are detected, it completes instantly
        without invoking the LLM.
        """
        _sync_status[db_id] = {
            "db_id":       db_id,
            "status":      "syncing",
            "step":        "diffing",
            "message":     "Detecting schema drift...",
            "started_at":  datetime.utcnow().isoformat(),
            "finished_at": None,
            "error":       None,
        }

        try:
            self.registry.update_sync_status(db_id, "syncing")

            # 1. Live tables from the actual DB
            _update_status(db_id, "syncing", "diffing", "Fetching live table list...")
            live_tables = set(fetch_tables_in_schema(db_id, db_type, schema_name))

            # 2. Currently indexed tables from vector store
            indexed_data = self.vector_store.get_all_indexed_tables(
                org_id=org_id, db_id=db_id
            )
            indexed_metas = indexed_data.get("metadatas", [])
            
            # Map table_name -> parsed indexed metadata dict
            indexed_table_map = {}
            for m in indexed_metas:
                tname = m.get("table_name")
                if tname:
                    try:
                        indexed_table_map[tname] = json.loads(m.get("json_data", "{}"))
                    except Exception:
                        pass
            
            indexed_tables = set(indexed_table_map.keys())

            # 3. Diff tables
            new_tables     = live_tables - indexed_tables
            removed_tables = indexed_tables - live_tables
            existing_tables = live_tables & indexed_tables

            logger.info(
                f"MetadataPipeline [{db_id}] SmartSync (pre-extraction): "
                f"new={len(new_tables)}, removed={len(removed_tables)}, "
                f"existing={len(existing_tables)}"
            )

            # 4. Extract raw schema metadata for all live tables
            _update_status(db_id, "syncing", "extracting_schema",
                           f"Extracting live schema for {len(live_tables)} tables...")
            extractor = SchemaExtractor(db_id=db_id, db_type=db_type, org_id=org_id)
            raw_tables = extractor.extract_full_metadata(
                schema_name=schema_name,
                table_names=list(live_tables)
            )

            # 5. Diff table columns and structure to find actual changes
            tables_to_describe = []
            tables_already_described = []
            
            def is_schema_identical(live_t: dict, idx_t: dict) -> bool:
                live_cols = live_t.get("columns", [])
                idx_cols = idx_t.get("columns", [])
                if len(live_cols) != len(idx_cols):
                    return False
                
                idx_col_map = {c["name"]: c for c in idx_cols}
                for lc in live_cols:
                    cname = lc["name"]
                    if cname not in idx_col_map:
                        return False
                    ic = idx_col_map[cname]
                    if lc.get("type") != ic.get("type"):
                        return False
                    if lc.get("nullable") != ic.get("nullable"):
                        return False
                    if lc.get("is_pk") != ic.get("is_pk"):
                        return False
                return True

            tables_to_describe = []
            tables_already_described = []
            tables_to_reindex = []

            for raw_table in raw_tables:
                tname = raw_table["table_name"]
                if tname in indexed_table_map:
                    idx_table = indexed_table_map[tname]
                    if is_schema_identical(raw_table, idx_table):
                        # Reuse existing descriptions
                        raw_table["description"] = idx_table.get("description", "")
                        idx_col_map = {c["name"]: c for c in idx_table.get("columns", [])}
                        for lc in raw_table.get("columns", []):
                            ic = idx_col_map.get(lc["name"])
                            if ic:
                                lc["description"] = ic.get("description", "")
                        
                        # Check if total_rows changed or was missing
                        if raw_table.get("total_rows") != idx_table.get("total_rows"):
                            tables_to_reindex.append(raw_table)
                        else:
                            tables_already_described.append(raw_table)
                        continue
                
                # If new or schema changed, mark for description generation
                tables_to_describe.append(raw_table)

            logger.info(
                f"MetadataPipeline [{db_id}] SmartSync diff results: "
                f"{len(tables_to_describe)} tables changed/new, "
                f"{len(tables_to_reindex)} metadata updated, "
                f"{len(tables_already_described)} tables unchanged."
            )

            # 6. Check if anything actually changed (including deletions)
            if not tables_to_describe and not tables_to_reindex and not removed_tables:
                # Absolute zero changes! Return instantly.
                _update_status(db_id, "synced", "complete", "Schema is already up to date. No changes detected.")
                self.registry.update_sync_status(db_id, "synced")
                _sync_status[db_id]["finished_at"] = datetime.utcnow().isoformat()
                
                if user_id:
                    try:
                        db_cfg = self.registry.get_db_config(db_id) or {}
                        db_name = db_cfg.get("display_name") or db_id
                        from api.routes.notifications.store import create_notification
                        create_notification(
                            org_id=org_id,
                            user_id=user_id,
                            type="sync_completed",
                            message=f'Database "{db_name}" is already up to date.',
                            metadata={"db_id": db_id, "db_name": db_name, "status": "success"},
                        )
                    except Exception as _ne:
                        logger.warning(f"smart_sync notification failed (non-fatal): {_ne}")
                return

            # 7. Remove deleted tables from vector store
            if removed_tables:
                _update_status(db_id, "syncing", "diffing",
                               f"Removing {len(removed_tables)} deleted tables...")
                for t in removed_tables:
                    try:
                        # Delete from all collections by org+db filter narrowed to table
                        for col in [
                            self.vector_store.table_collection,
                            self.vector_store.column_collection,
                            self.vector_store.value_collection,
                        ]:
                            where = {
                                "$and": [
                                    {"org_id": {"$eq": org_id}},
                                    {"db_id":  {"$eq": db_id}},
                                    {"table_name": {"$eq": t}},
                                ]
                            }
                            res = col.get(where=where)
                            ids = res.get("ids", [])
                            if ids:
                                col.delete(ids=ids)
                    except Exception as e:
                        logger.warning(
                            f"MetadataPipeline: Could not delete table '{t}' — {e}"
                        )

            # 8. Generate descriptions only for new/changed tables
            enriched_tables = []
            tables_to_index = []
            if tables_to_describe:
                _update_status(db_id, "syncing", "generating_descriptions",
                               f"Generating LLM descriptions for {len(tables_to_describe)} changed/new tables...")
                newly_enriched = generate_descriptions(
                    tables=tables_to_describe, org_id=org_id, db_id=db_id
                )
                # Detect entities for newly described tables
                _update_status(db_id, "syncing", "detecting_entities",
                               f"Detecting column entities/identifiers for {len(newly_enriched)} tables...")
                newly_enriched = detect_entities(
                    tables=newly_enriched, org_id=org_id, db_id=db_id
                )
                enriched_tables.extend(newly_enriched)
                tables_to_index.extend(newly_enriched)
                
            if tables_to_reindex:
                tables_to_index.extend(tables_to_reindex)
                
            if tables_to_index:
                # Index the newly created/changed/reindexed tables into vector store
                _update_status(db_id, "syncing", "indexing",
                               f"Indexing {len(tables_to_index)} tables...")
                self.vector_store.index_schemas(
                    tables_to_index, org_id=org_id, db_id=db_id
                )
            
            # Combine all current tables (unchanged + newly enriched + reindexed) to rebuild cleaning config
            all_current_tables = tables_already_described + tables_to_reindex + enriched_tables

            self.registry.update_sync_status(db_id, "synced")

            # Rebuild cleaning config
            try:
                write_cleaning_config(all_current_tables, org_id, db_id)
            except Exception as _e:
                logger.warning(
                    f"MetadataPipeline [{db_id}]: cleaning config write failed (non-fatal): {_e}"
                )

            _sync_status[db_id].update({
                "status":      "synced",
                "step":        "complete",
                "message":     (
                    f"Sync complete: {len(tables_to_describe)} changed/new, "
                    f"{len(tables_to_reindex)} metadata updated, "
                    f"{len(removed_tables)} removed, "
                    f"{len(tables_already_described)} unchanged."
                ),
                "finished_at": datetime.utcnow().isoformat(),
            })
            logger.info(f"MetadataPipeline [{db_id}]: Smart sync complete.")

            if user_id:
                try:
                    db_cfg = self.registry.get_db_config(db_id) or {}
                    db_name = db_cfg.get("display_name") or db_id
                    from api.routes.notifications.store import create_notification
                    create_notification(
                        org_id=org_id,
                        user_id=user_id,
                        type="sync_completed",
                        message=f'Database "{db_name}" synced successfully.',
                        metadata={"db_id": db_id, "db_name": db_name, "status": "success"},
                    )
                except Exception as _ne:
                    logger.warning(f"smart_sync notification failed (non-fatal): {_ne}")

        except Exception as e:
            error_msg = str(e)
            logger.error(f"MetadataPipeline [{db_id}]: Smart sync FAILED — {error_msg}")
            logger.error(traceback.format_exc())
            self.registry.update_sync_status(db_id, "error")
            _sync_status[db_id].update({
                "status":      "error",
                "step":        "failed",
                "message":     error_msg,
                "finished_at": datetime.utcnow().isoformat(),
                "error":       error_msg,
            })

            if user_id:
                try:
                    db_cfg = self.registry.get_db_config(db_id) or {}
                    db_name = db_cfg.get("display_name") or db_id
                    from api.routes.notifications.store import create_notification
                    create_notification(
                        org_id=org_id,
                        user_id=user_id,
                        type="sync_completed",
                        message=f'Database "{db_name}" sync failed.',
                        metadata={"db_id": db_id, "db_name": db_name, "status": "failed"},
                    )
                except Exception as _ne:
                    logger.warning(f"smart_sync error notification failed (non-fatal): {_ne}")

        finally:
            try:
                from pipeline.connection_manager import close_pool
                close_pool(db_id, evict_registry=False)
            except Exception as e:
                logger.warning(f"MetadataPipeline: Failed to close pool after smart_sync: {e}")
