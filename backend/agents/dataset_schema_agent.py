import os
import sys
import json
import traceback

# Add backend directory to path if not already there
backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from agents.llm_calls.llm_config import _DEFAULT_MODEL_1
from agents.llm_calls.global_llm_call import call_global_llm
from utils.logger import logger
from prompts.loader import load

SYSTEM_PROMPT = load("agent_prompts/local_datasets/create_table_query.txt")

class DatasetSchemaAgent:
    """
    Agent to analyze local schema.json and generate PostgreSQL CREATE TABLE queries.
    """

    def generate_create_table_sql(self, schema_data) -> str:
        """
        Generates CREATE TABLE sql based on schema data structure (list or dict).
        
        Args:
            schema_data: Parsed contents of schema.json (list of tables).
        
        Returns:
            str: Generated SQL query/queries.
        """
        try:
            schema_str = json.dumps(schema_data, indent=2)
            
            human_prompt = (
                f"Please analyze this schema and generate the PostgreSQL CREATE TABLE SQL:\n\n"
                f"{schema_str}\n\n"
                f"SQL Queries:"
            )

            raw_res, _ = call_global_llm(
                model_name=_DEFAULT_MODEL_1,
                system_prompt=SYSTEM_PROMPT,
                human_prompt=human_prompt,
                step_name="Generate CREATE TABLE SQL"
            )
            
            sql_output = raw_res.strip()
            
            # Print the SQL to CLI right now
            print("\n" + "=" * 50)
            print("GENERATED SQL QUERY:")
            print("=" * 50)
            print(sql_output)
            print("=" * 50 + "\n")
            
            return sql_output

        except Exception as e:
            logger.error(f"DatasetSchemaAgent error: {e}")
            logger.error(traceback.format_exc())
            return ""

    def run(self, schema_json_path: str) -> str:
        """
        Loads schema.json from path, runs LLM profiling, and prints SQL.
        """
        if not os.path.exists(schema_json_path):
            print(f"Error: Schema path '{schema_json_path}' does not exist.", file=sys.stderr)
            return ""
            
        try:
            with open(schema_json_path, "r", encoding="utf-8") as f:
                schema_data = json.load(f)
                
            sql_output = self.generate_create_table_sql(schema_data)
            
            # Save to table_creation.sql in the same directory as schema.json
            if sql_output:
                output_dir = os.path.dirname(os.path.abspath(schema_json_path))
                sql_file_path = os.path.join(output_dir, "table_creation.sql")
                with open(sql_file_path, "w", encoding="utf-8") as sf:
                    sf.write(sql_output)
                print(f"Saved generated SQL to: {sql_file_path}")
                
            return sql_output
        except Exception as e:
            logger.error(f"Failed to read schema.json or write SQL at {schema_json_path}: {e}")
            return ""

if __name__ == "__main__":
    agent = DatasetSchemaAgent()
    
    # Check if a custom schema path was provided in arguments
    if len(sys.argv) > 1:
        schema_path = sys.argv[1]
    else:
        # Fallback to a test directory in dataset_storage if it exists
        test_path = os.path.join(backend_dir, "dataset_storage", "test_org", "test_user", "pizza_menu_csv", "schema.json")
        if os.path.exists(test_path):
            schema_path = test_path
        else:
            schema_path = ""
            print("Usage: python backend/agents/dataset_schema_agent.py <path_to_schema.json>")
            print("No default test schema.json found.")
            sys.exit(1)
            
    print(f"Running DatasetSchemaAgent on: {schema_path}")
    agent.run(schema_path)
