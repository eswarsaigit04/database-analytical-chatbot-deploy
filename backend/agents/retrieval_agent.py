import os

from utils.logger import logger
from typing import List, Dict, Set
import json
import traceback


class RetrievalAgent:
    """
    Agent 4: Retrieves relevant schema chunks from the vector store.

    Steps:
      1. Triple search: table_chunks, column_chunks, value_chunks
         (filtered by org_id + db_id)
      2. Multi-hop FK expansion: if a retrieved table references another
         table via FK and that table was not retrieved, add it
      3. Deduplication across all sub-queries
    """

    def __init__(self, vector_store):
        self.vs = vector_store

    def run(
        self,
        sub_queries: List[str],
        query: str,
        org_id: str,
        db_id: str
    ) -> List[Dict]:
        """
        Args:
            sub_queries: Atomic sub-queries from QuerySplitterAgent.
            query: Original full user query (for value matching).
            org_id: Organization identifier for filtering.
            db_id: Database identifier for filtering.

        Returns:
            Deduplicated, enriched list of table schema dicts.
        """
        try:
            table_names_to_fetch: Set[str] = set()
            matched_values: Dict[tuple, Set[str]] = {}  # (table, col) -> set of values

            # ------------------------------------------------------------------
            # Step 1: Triple Vector Search (per sub-query)
            # ------------------------------------------------------------------
            for sub_q in sub_queries:
                # A. Table-level search
                t_results = self.vs.search_relevant_tables(sub_q, top_k=3, org_id=org_id, db_id=db_id)
                for r in t_results:
                    table_names_to_fetch.add(r["table_name"])

                # B. Column-level search
                c_results = self.vs.search_relevant_columns(sub_q, top_k=5, org_id=org_id, db_id=db_id)
                for r in c_results:
                    table_names_to_fetch.add(r["table_name"])

                # C. Value-level search (categorical values)
                v_results = self.vs.search_relevant_values(sub_q, top_k=5, org_id=org_id, db_id=db_id)
                for r in v_results:
                    t_name = r["table_name"]
                    c_name = r["column_name"]
                    val = r.get("value", "")
                    table_names_to_fetch.add(t_name)
                    key = (t_name, c_name)
                    if key not in matched_values:
                        matched_values[key] = set()
                    if val:
                        matched_values[key].add(val)

            if not table_names_to_fetch:
                logger.warning("RetrievalAgent: No relevant tables found.")
                return []

            logger.info(f"RetrievalAgent: Initially retrieved tables: {table_names_to_fetch}")

            # ------------------------------------------------------------------
            # Step 2: Fetch & enrich metadata for each retrieved table
            # ------------------------------------------------------------------
            final_schemas = self._fetch_and_enrich(
                query, table_names_to_fetch, matched_values, org_id, db_id
            )

            # ------------------------------------------------------------------
            # Step 3: Multi-hop FK Expansion
            # ------------------------------------------------------------------
            final_schemas = self._expand_foreign_keys(
                table_names_to_fetch, final_schemas, org_id, db_id
            )

            # ------------------------------------------------------------------
            # Step 4: Schema Optimization (Remove null fields)
            # ------------------------------------------------------------------
            final_schemas = self._optimize_schema(final_schemas)

            logger.info(f"RetrievalAgent: Final table count after expansion: {len(final_schemas)}")
            # logger.info(f"RetrievalAgent: Final schemas: {json.dumps(final_schemas, indent=2)}")
            return final_schemas

        except Exception as e:
            logger.error(f"RetrievalAgent error: {e}")
            logger.error(traceback.format_exc())
            return []

    # --------------------------------------------------------------------------
    # Private helpers
    # --------------------------------------------------------------------------

    def _fetch_and_enrich(
        self,
        query: str,
        table_names: Set[str],
        matched_values: Dict[tuple, Set[str]],
        org_id: str,
        db_id: str
    ) -> List[Dict]:
        """
        Fetches full table metadata from vector store and enriches columns
        with the values matched from the value-level search.
        """
        final_schemas = []
        query_lower = query.lower()

        for t_name in table_names:
            raw = self.vs.get_table_by_name(t_name, org_id=org_id, db_id=db_id)
            if not raw:
                continue

            table_meta = json.loads(raw.get("json_data", "{}"))
            enriched_columns = []

            for col in table_meta.get("columns", []):
                c_name = col.get("name", "")
                all_unique = col.get("unique_values", [])
                matched_for_col = matched_values.get((t_name, c_name), set())

                # Also keyword-match values from the original query
                for val in all_unique:
                    if val and str(val).lower() in query_lower:
                        matched_for_col.add(val)

                col["matched_unique_values"] = list(matched_for_col)
                # Show matched values if any, otherwise show first 5
                col["unique_values"] = (
                    list(matched_for_col) if matched_for_col else all_unique[:5]
                )
                enriched_columns.append(col)

            table_meta["columns"] = enriched_columns
            final_schemas.append(table_meta)

        return final_schemas

    def _expand_foreign_keys(
        self,
        initial_tables: Set[str],
        current_schemas: List[Dict],
        org_id: str,
        db_id: str
    ) -> List[Dict]:
        """
        Walks FK relationships and adds referenced tables that were
        not retrieved in the initial vector search.
        """
        visited: Set[str] = set(initial_tables)
        to_expand = list(initial_tables)

        while to_expand:
            current_t = to_expand.pop(0)
            raw = self.vs.get_table_by_name(current_t, org_id=org_id, db_id=db_id)
            if not raw:
                continue

            table_meta = json.loads(raw.get("json_data", "{}"))
            for col in table_meta.get("columns", []):
                fk_table = col.get("foreign_key_table")
                if fk_table and fk_table not in visited:
                    visited.add(fk_table)
                    to_expand.append(fk_table)
                    logger.info(f"RetrievalAgent: FK expansion → adding '{fk_table}'")
                    fk_raw = self.vs.get_table_by_name(fk_table, org_id=org_id, db_id=db_id)
                    if fk_raw:
                        current_schemas.append(json.loads(fk_raw.get("json_data", "{}")))

        return current_schemas

    def _optimize_schema(self, schemas: List[Dict]) -> List[Dict]:
        """
        Aggressively removes redundant or low-value fields to reduce token usage.
        """
        # Table-level fields to remove
        table_keys_to_remove = [
            "org_id", "db_id", "db_type", "schema_name", "schema", "ddl", "sample_rows"
        ]
        # Column-level fields to remove
        column_keys_to_remove = [
            "is_categorical", "sample_values", "default_val", "nullable"
        ]
        # Fields to remove only if they are None or empty
        conditional_keys = [
            "is_primary_key", "is_pk", "foreign_key_table", "foreign_key_column",
            "matched_unique_values", "unique_values", "description"
        ]

        for table in schemas:
            # 1. Remove table-level fields
            for key in table_keys_to_remove:
                if key in table:
                    del table[key]

            # 2. Check conditional table-level fields
            if table.get("description") is None:
                if "description" in table: del table["description"]

            # 3. Optimize columns
            for col in table.get("columns", []):
                # Remove fixed column-level fields
                for key in column_keys_to_remove:
                    if key in col:
                        del col[key]

                # Remove conditional fields (None or empty)
                for key in conditional_keys:
                    if key in col:
                        val = col[key]
                        if val is None or (isinstance(val, list) and not val):
                            del col[key]
        return schemas


# example usage:
if __name__ == "__main__":
    from services.vector_store import VectorStore
    vector_store = VectorStore()
    retrieval_agent = RetrievalAgent(vector_store)
    sub_queries = ["how many matters in the table and plot those all with the organization wise"]
    query = "how many matters in the table and plot those all with the organization wise"
    org_id = "transport-540f46"
    db_id = "a94755d5-97de-4676-97be-aedf33dacb41"
    result = retrieval_agent.run(sub_queries, query, org_id, db_id)
    print(json.dumps(result, indent=2))
