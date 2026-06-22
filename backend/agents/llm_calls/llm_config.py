import sys
import os

_BACKEND_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if _BACKEND_ROOT not in sys.path:
    sys.path.insert(0, _BACKEND_ROOT)

from dotenv import load_dotenv
# pyrefly: ignore [missing-import]
from pydo import Client

load_dotenv(dotenv_path=os.path.join(_BACKEND_ROOT, ".env"))

_DEFAULT_MODEL_1 = os.environ.get("DEFAULT_MODEL_1", "openai-gpt-oss-20b")
_DEFAULT_MODEL_2 = os.environ.get("DEFAULT_MODEL_2", "openai-gpt-oss-120b")

client = Client(token=os.environ.get("LLM_API_KEY"))

# Centralized model configurations loaded directly from environment variables
ANALYSIS_AGENT_MODEL = os.environ.get("analysis_agent_model_name", _DEFAULT_MODEL_1)
CLASSIFICATION_AGENT_MODEL = os.environ.get("classification_agent_model_name", _DEFAULT_MODEL_1)
DB_QUERY_CLASSIFIER_AGENT_MODEL = os.environ.get("db_query_classifier_agent_model_name", _DEFAULT_MODEL_1)
GREET_AGENT_MODEL = os.environ.get("greet_agent_model_name", _DEFAULT_MODEL_1)
PYTHON_CRITIC_AGENT_MODEL = os.environ.get("python_critic_agent_model_name", _DEFAULT_MODEL_1)
PYTHON_ROUTER_AGENT_MODEL = os.environ.get("python_router_agent_model_name", _DEFAULT_MODEL_1)
QUERY_REFORMULATOR_AGENT_MODEL = os.environ.get("query_reformulator_agent_model_name", _DEFAULT_MODEL_1)
QUERY_SPLITTER_AGENT_MODEL = os.environ.get("query_splitter_agent_model_name", _DEFAULT_MODEL_1)
QUERY_UNDERSTANDING_AGENT_MODEL = os.environ.get("query_understanding_agent_model_name", _DEFAULT_MODEL_1)
SQL_CRITIC_AGENT_MODEL = os.environ.get("sql_critic_agent_model_name", _DEFAULT_MODEL_1)
SQL_GENERATOR_AGENT_MODEL = os.environ.get("sql_generator_agent_model_name", _DEFAULT_MODEL_1)
SUMMARY_AGENT_MODEL = os.environ.get("summary_agent_model_name", _DEFAULT_MODEL_1)
DASHBOARD_MODEL = os.environ.get("DASHBOARD_MODEL", _DEFAULT_MODEL_1)
DOMAIN_DETECT_MODEL = os.environ.get("DOMAIN_DETECT_MODEL", _DEFAULT_MODEL_1)
FOLLOW_UP_AGENT_MODEL = os.environ.get("follow_up_agent_model_name", _DEFAULT_MODEL_1)
