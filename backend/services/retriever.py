import json
from typing import List, Dict, Set
from utils.logger import logger

class Retriever:
    """
    Encapsulates the triple-search and relational expansion logic for schema retrieval.
    """
    def __init__(self, vector_store, llm):
        self.vector_store = vector_store
        self.llm = llm

    def retrieve_relevant_schema(self, query: str, sub_queries: List[str]) -> List[Dict]:
        """
        Main entry point for retrieving enriched schema context.
        """
        # 1. Triple Search & Deduplication
        table_names_to_fetch = set()
        matched_values = {} # (table, col) -> set of values

        for sub_q in sub_queries:
            # A. Search Tables
            t_results = self.vector_store.search_relevant_tables(sub_q, top_k=2)
            for res in t_results:
                table_names_to_fetch.add(res["table_name"])

            # B. Search Columns
            c_results = self.vector_store.search_relevant_columns(sub_q, top_k=3)
            for res in c_results:
                table_names_to_fetch.add(res["table_name"])

            # C. Search Values (Semantic match for data)
            v_results = self.vector_store.search_relevant_values(sub_q, top_k=3)
            for res in v_results:
                t_name, c_name, val = res["table_name"], res["column_name"], res["value"]
                table_names_to_fetch.add(t_name)
                if (t_name, c_name) not in matched_values:
                    matched_values[(t_name, c_name)] = set()
                matched_values[(t_name, c_name)].add(val)

        if not table_names_to_fetch:
            return []

        # 2. Fetch and Enrich Metadata
        final_schemas = self._merge_and_enrich(query, table_names_to_fetch, matched_values)

        # 3. Relational Expansion (Foreign Keys)
        final_schemas = self._expand_relations(table_names_to_fetch, final_schemas)

        return final_schemas

    def _merge_and_enrich(self, query: str, table_names: Set[str], matched_values: Dict) -> List[Dict]:
        final_schemas = []
        for t_name in table_names:
            table_meta_raw = self.vector_store.get_table_by_name(t_name)
            if not table_meta_raw:
                continue

            table_meta = json.loads(table_meta_raw["json_data"])

            # Filter and enrich columns for this table
            enriched_columns = []
            for col in table_meta.get("columns", []):
                c_name = col["name"]

                # Perform Dynamic Unique Value Filtering
                all_uniques = col.get("unique_values", [])
                matched_for_col = matched_values.get((t_name, c_name), set())

                # Simple keyword matching for extra coverage
                query_lower = query.lower()
                for val in all_uniques:
                    if val and str(val).lower() in query_lower:
                        matched_for_col.add(val)

                col["matched_unique_values"] = list(matched_for_col)
                if not col["matched_unique_values"]:
                    col["unique_values"] = all_uniques[:5]
                else:
                    col["unique_values"] = col["matched_unique_values"]

                enriched_columns.append(col)

            table_meta["columns"] = enriched_columns
            final_schemas.append(table_meta)
        return final_schemas

    def _expand_relations(self, initial_tables: Set[str], current_schemas: List[Dict]) -> List[Dict]:
        expanded_table_names = set(initial_tables)
        to_expand = list(initial_tables)

        while to_expand:
            current_t = to_expand.pop(0)
            table_meta_raw = self.vector_store.get_table_by_name(current_t)
            if not table_meta_raw: continue

            table_meta = json.loads(table_meta_raw["json_data"])
            for col in table_meta.get("columns", []):
                fk_table = col.get("foreign_key_table")
                if fk_table and fk_table not in expanded_table_names:
                    expanded_table_names.add(fk_table)
                    to_expand.append(fk_table)
                    # Fetch and add to final_schemas
                    new_table_meta_raw = self.vector_store.get_table_by_name(fk_table)
                    if new_table_meta_raw:
                        current_schemas.append(json.loads(new_table_meta_raw["json_data"]))
        return current_schemas
