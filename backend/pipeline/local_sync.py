"""
pipeline/local_sync.py
========================
Handles the background sync worker for local storage sheet datasets.
Extracts schema, calls the description generator, and saves metadata as UUID.json.
"""

import os
import uuid
import json
import threading
import traceback
from datetime import datetime

from utils.logger import logger
from pipeline.local_extractor import extract_local_metadata
from pipeline.description_generator import generate_descriptions
from pipeline.entity_detector import detect_entities
from pipeline.metadata_pipeline import _sync_status, _update_status
from services.vector_store import VectorStore

def run_local_sync(db_id: str, org_id: str, user_id: str, display_name: str) -> None:
    """
    Kicks off a local dataset sync worker in a background daemon thread.
    """
    _sync_status[db_id] = {
        "db_id":       db_id,
        "status":      "syncing",
        "step":        "starting",
        "message":     "Pipeline starting for local dataset...",
        "started_at":  datetime.utcnow().isoformat(),
        "finished_at": None,
        "error":       None,
    }
    logger.info(f"LocalSync [{db_id}]: Starting background sync for display_name='{display_name}'")

    def worker():
        try:
            # 1. Resolve storage directory path
            _here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            storage_dir = os.path.join(_here, "dataset_storage", org_id, user_id, display_name)

            _update_status(db_id, "syncing", "extracting_schema",
                           f"Extracting local datasets in '{display_name}'...")

            # 2. Extract raw schema metadata
            raw_tables = extract_local_metadata(storage_dir, org_id)
            if not raw_tables:
                raise ValueError(
                    f"No valid CSV or Excel files found in '{display_name}' to sync."
                )

            _update_status(db_id, "syncing", "extracting_schema",
                           f"Extracted schema for {len(raw_tables)} file(s).")

            # 3. Check if a UUID.json already exists to reuse the filename
            uuid_str = None
            if os.path.exists(storage_dir):
                for f in os.listdir(storage_dir):
                    if f.endswith(".json") and not f.endswith("_desc.json"):
                        name_part = os.path.splitext(f)[0]
                        if len(name_part) == 36:  # Simple UUID format check
                            uuid_str = name_part
                            break

            if not uuid_str:
                uuid_str = str(uuid.uuid4())

            # 4. Generate LLM descriptions
            _update_status(db_id, "syncing", "generating_descriptions",
                           f"Generating LLM descriptions for {len(raw_tables)} tables...")

            enriched_tables = generate_descriptions(
                tables=raw_tables,
                org_id=org_id,
                db_id=uuid_str,
                output_dir=storage_dir
            )

            # 4.5. Detect column entities and identifiers
            _update_status(db_id, "syncing", "detecting_entities",
                           f"Detecting column entities/identifiers for {len(enriched_tables)} tables...")

            enriched_tables = detect_entities(
                tables=enriched_tables,
                org_id=org_id,
                db_id=uuid_str,
                output_dir=storage_dir
            )

            # Replace generated uuid_desc.json to uuid.json
            desc_json_path = os.path.join(storage_dir, f"{uuid_str}_desc.json")
            final_json_path = os.path.join(storage_dir, f"{uuid_str}.json")
            if os.path.exists(desc_json_path):
                os.replace(desc_json_path, final_json_path)
            else:
                # Fallback to write directly if for some reason the file wasn't created
                with open(final_json_path, "w", encoding="utf-8") as f:
                    json.dump(enriched_tables, f, indent=2, default=str)

            # 5. Vector indexing
            _update_status(db_id, "syncing", "indexing",
                           f"Indexing {len(enriched_tables)} file(s) into vector store...")

            vector_store = VectorStore()
            vector_store.index_schemas(
                enriched_tables,
                org_id=org_id,
                db_id=uuid_str,
            )

            _sync_status[db_id].update({
                "status":      "synced",
                "step":        "complete",
                "message":     f"Successfully synced and indexed {len(enriched_tables)} file(s) as {uuid_str}.json.",
                "finished_at": datetime.utcnow().isoformat(),
            })
            logger.info(f"LocalSync [{db_id}]: Sync complete. Saved and indexed {uuid_str}.json.")

        except Exception as e:
            error_msg = str(e)
            logger.error(f"LocalSync [{db_id}]: Sync worker FAILED — {error_msg}")
            logger.error(traceback.format_exc())
            _sync_status[db_id].update({
                "status":      "error",
                "step":        "failed",
                "message":     error_msg,
                "finished_at": datetime.utcnow().isoformat(),
                "error":       error_msg,
            })

    t = threading.Thread(target=worker, daemon=True)
    t.start()
