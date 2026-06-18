import chromadb
from chromadb.utils import embedding_functions
from chromadb.errors import InternalError as ChromaInternalError
import os
from typing import List, Dict, Optional
import json
import traceback
from utils.logger import logger
from storage.schema_setup import (
    COLLECTION_TABLES, COLLECTION_COLUMNS, COLLECTION_VALUES,
    make_table_id, make_column_id, make_value_id,
    is_categorical, MAX_UNIQUE_VALUES_STORED
)


class VectorStore:
    """
    Manages ChromaDB triple-collection schema retrieval.

    Collections:
      - table_metadata   : one doc per table
      - column_metadata  : one doc per column
      - value_metadata   : one doc per unique categorical value

    All records include org_id and db_id in metadata for filtered retrieval.
    IDs are namespaced: {org_id}__{db_id}__{table} to prevent cross-org collisions.
    """

    def __init__(self, db_path: str = None):
        if db_path is None:
            db_path = os.getenv("CHROMA_DB_PATH", "./chroma_db")
        self.client = chromadb.PersistentClient(path=db_path)
        self.embedding_fn = embedding_functions.DefaultEmbeddingFunction()
        logger.info(f"VectorStore: Initialized ChromaDB at '{db_path}'")

        self.table_collection = self.client.get_or_create_collection(
            name=COLLECTION_TABLES,
            embedding_function=self.embedding_fn
        )
        self.column_collection = self.client.get_or_create_collection(
            name=COLLECTION_COLUMNS,
            embedding_function=self.embedding_fn
        )
        self.value_collection = self.client.get_or_create_collection(
            name=COLLECTION_VALUES,
            embedding_function=self.embedding_fn
        )

    # --------------------------------------------------------------------------
    # Indexing
    # --------------------------------------------------------------------------

    def index_schemas(
        self,
        structured_data: List[Dict],
        org_id: str = "default",
        db_id: str = "default"
    ):
        """
        Indexes tables, columns, and unique values into separate collections.

        Args:
            structured_data: List of table metadata dicts (each with table_name, columns, etc.)
            org_id: Organization identifier (used as filter key).
            db_id: Database identifier (used as filter key).
        """
        tables = (
            structured_data
            if isinstance(structured_data, list)
            else structured_data.get("tables", [])
        )

        table_ids, table_docs, table_metas = [], [], []
        column_ids, column_docs, column_metas = [], [], []
        value_ids, value_docs, value_metas = [], [], []

        for table in tables:
            t_name = table.get("table_name", "")
            t_desc = table.get("description", "") or ""

            # Namespaced ID to prevent collision across orgs/dbs
            t_id = make_table_id(org_id, db_id, t_name)

            # ----------------------------------------------------------------
            # 1. Table-level indexing
            # ----------------------------------------------------------------
            table_ids.append(t_id)
            table_docs.append(f"Table: {t_name}. Description: {t_desc}")
            table_metas.append({
                "table_name": t_name,
                "org_id": org_id,
                "db_id": db_id,
                "json_data": json.dumps(table, default=str)
            })

            # ----------------------------------------------------------------
            # 2. Column-level indexing
            # ----------------------------------------------------------------
            for col in table.get("columns", []):
                c_name = col.get("name", "")
                c_desc = col.get("description", "") or ""
                c_type = col.get("type", "") or ""

                col_id = make_column_id(org_id, db_id, t_name, c_name)
                column_ids.append(col_id)
                column_docs.append(
                    f"Column: {c_name} in Table: {t_name}. "
                    f"Type: {c_type}. Description: {c_desc}"
                )
                column_metas.append({
                    "table_name": t_name,
                    "column_name": c_name,
                    "org_id": org_id,
                    "db_id": db_id,
                    "json_data": json.dumps(col, default=str)
                })

                # ------------------------------------------------------------
                # 3. Value-level indexing (categorical columns only)
                # ------------------------------------------------------------
                unique_vals = col.get("unique_values", [])
                if unique_vals and isinstance(unique_vals, list):
                    for val in unique_vals[:MAX_UNIQUE_VALUES_STORED]:
                        if val and isinstance(val, str) and len(val) < 100:
                            v_id = make_value_id(org_id, db_id, t_name, c_name, val)
                            value_ids.append(v_id)
                            value_docs.append(
                                f"Value: {val} in Column: {c_name} (Table: {t_name})"
                            )
                            value_metas.append({
                                "table_name": t_name,
                                "column_name": c_name,
                                "value": val,
                                "org_id": org_id,
                                "db_id": db_id,
                            })

        # Upsert tables
        if table_ids:
            logger.info(f"VectorStore: Indexing {len(table_ids)} tables for {org_id}/{db_id}")
            self.table_collection.upsert(
                ids=table_ids, documents=table_docs, metadatas=table_metas
            )

        # Upsert columns (chunked)
        if column_ids:
            logger.info(f"VectorStore: Indexing {len(column_ids)} columns")
            for i in range(0, len(column_ids), 500):
                self.column_collection.upsert(
                    ids=column_ids[i:i+500],
                    documents=column_docs[i:i+500],
                    metadatas=column_metas[i:i+500]
                )

        # Upsert values (chunked)
        if value_ids:
            logger.info(f"VectorStore: Indexing {len(value_ids)} unique values")
            for i in range(0, len(value_ids), 500):
                self.value_collection.upsert(
                    ids=value_ids[i:i+500],
                    documents=value_docs[i:i+500],
                    metadatas=value_metas[i:i+500]
                )

        logger.info("VectorStore: Indexing complete.")

    # --------------------------------------------------------------------------
    # Search Methods
    # --------------------------------------------------------------------------

    def search_relevant_tables(
        self,
        query: str,
        top_k: int = 3,
        org_id: Optional[str] = None,
        db_id: Optional[str] = None
    ) -> List[Dict]:
        return self._search(self.table_collection, query, top_k, org_id, db_id)

    def search_relevant_columns(
        self,
        query: str,
        top_k: int = 5,
        org_id: Optional[str] = None,
        db_id: Optional[str] = None
    ) -> List[Dict]:
        return self._search(self.column_collection, query, top_k, org_id, db_id)

    def search_relevant_values(
        self,
        query: str,
        top_k: int = 5,
        org_id: Optional[str] = None,
        db_id: Optional[str] = None
    ) -> List[Dict]:
        return self._search(self.value_collection, query, top_k, org_id, db_id)

    def _search(
        self,
        collection,
        query: str,
        top_k: int,
        org_id: Optional[str],
        db_id: Optional[str]
    ) -> List[Dict]:
        """
        Internal search with optional org_id + db_id filtering.
        """
        try:
            # ChromaDB raises an InternalError ("Nothing found on disk") when the
            # HNSW index has never been written — i.e. the collection is empty.
            # Short-circuit here to avoid the noisy error and unnecessary work.
            if collection.count() == 0:
                return []

            kwargs = {
                "query_texts": [query],
                "n_results": top_k
            }

            # Build ChromaDB where filter
            if org_id and db_id:
                kwargs["where"] = {
                    "$and": [
                        {"org_id": {"$eq": org_id}},
                        {"db_id": {"$eq": db_id}}
                    ]
                }
            elif org_id:
                kwargs["where"] = {"org_id": {"$eq": org_id}}
            elif db_id:
                kwargs["where"] = {"db_id": {"$eq": db_id}}

            results = collection.query(**kwargs)

            if results and results.get("metadatas"):
                return list(results["metadatas"][0])
            return []

        except ChromaInternalError as e:
            # Treat empty-index errors as "no results" — schema sync hasn't run yet.
            logger.debug(f"VectorStore: '{collection.name}' index not ready yet (empty collection): {e}")
            return []
        except Exception as e:
            logger.error(f"VectorStore: Search error in '{collection.name}': {e}")
            logger.error(traceback.format_exc())
            return []

    # --------------------------------------------------------------------------
    # Direct Lookup
    # --------------------------------------------------------------------------

    def get_table_by_name(
        self,
        table_name: str,
        org_id: Optional[str] = None,
        db_id: Optional[str] = None
    ) -> Optional[Dict]:
        """
        Fetches a single table's metadata by name.
        Tries namespaced ID first (org_id__db_id__table), then falls back to plain name.
        """
        try:
            # Try namespaced ID
            if org_id and db_id:
                namespaced_id = make_table_id(org_id, db_id, table_name)
                res = self.table_collection.get(ids=[namespaced_id])
                if res and res.get("metadatas") and res["metadatas"][0]:
                    return res["metadatas"][0]

            # Fallback to plain table_name (legacy / default org support)
            res = self.table_collection.get(ids=[table_name])
            if res and res.get("metadatas") and res["metadatas"][0]:
                return res["metadatas"][0]

            return None

        except Exception as e:
            logger.error(f"VectorStore: get_table_by_name error for '{table_name}': {e}")
            return None

    def get_all_indexed_tables(
        self,
        org_id: Optional[str] = None,
        db_id: Optional[str] = None,
        limit: int = 1000,
        offset: int = 0
    ) -> Dict:
        """
        Returns indexed table records, optionally filtered by org_id + db_id.

        Parameters
        ----------
        limit : int, default 1000
            Maximum number of tables to return. Set to prevent loading thousands.
        offset : int, default 0
            Pagination offset. Use for paginated loading.
        """
        try:
            where_clause = None
            if org_id and db_id:
                where_clause = {
                    "$and": [
                        {"org_id": {"$eq": org_id}},
                        {"db_id": {"$eq": db_id}}
                    ]
                }
            elif org_id:
                where_clause = {"org_id": {"$eq": org_id}}
            elif db_id:
                where_clause = {"db_id": {"$eq": db_id}}

            if where_clause:
                return self.table_collection.get(
                    where=where_clause,
                    limit=limit,
                    offset=offset
                )
            return self.table_collection.get(limit=limit, offset=offset)
        except Exception as e:
            logger.error(f"VectorStore: get_all_indexed_tables error: {e}")
            return {}

    def get_table_names_only(
        self,
        org_id: Optional[str] = None,
        db_id: Optional[str] = None
    ) -> List[str]:
        """
        Fast path: returns only table names for quick listing.
        Avoids parsing heavy JSON data. Use when full details not needed.
        """
        try:
            where_clause = None
            if org_id and db_id:
                where_clause = {
                    "$and": [
                        {"org_id": {"$eq": org_id}},
                        {"db_id": {"$eq": db_id}}
                    ]
                }
            elif org_id:
                where_clause = {"org_id": {"$eq": org_id}}
            elif db_id:
                where_clause = {"db_id": {"$eq": db_id}}

            if where_clause:
                result = self.table_collection.get(where=where_clause, limit=10000)
            else:
                result = self.table_collection.get(limit=10000)

            return [m.get("table_name", "") for m in result.get("metadatas", [])]
        except Exception as e:
            logger.error(f"VectorStore: get_table_names_only error: {e}")
            return []

    def delete_by_org_db(self, org_id: str, db_id: str) -> None:
        """
        Deletes ALL vector store entries for a given org_id + db_id.
        Used by the reset pipeline (P2).
        """
        where_filter = {
            "$and": [
                {"org_id": {"$eq": org_id}},
                {"db_id": {"$eq": db_id}}
            ]
        }
        try:
            for collection in [
                self.table_collection,
                self.column_collection,
                self.value_collection
            ]:
                results = collection.get(where=where_filter)
                ids_to_delete = results.get("ids", [])
                if ids_to_delete:
                    collection.delete(ids=ids_to_delete)
                    logger.info(
                        f"VectorStore: Deleted {len(ids_to_delete)} records "
                        f"from '{collection.name}' for {org_id}/{db_id}"
                    )
        except Exception as e:
            logger.error(f"VectorStore: delete_by_org_db error: {e}")
            logger.error(traceback.format_exc())
