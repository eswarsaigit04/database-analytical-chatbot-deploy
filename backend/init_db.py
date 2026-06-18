import os
import sys
import traceback
from dotenv import load_dotenv

# Resolve path to backend/.env
_backend_dir = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(_backend_dir, ".env"))

# Import pool initialization
from storage.schema_manager import init_db_pool

# Import all ensure_table functions
from pipeline.db_registry import DBRegistry
from storage.chat_store import ensure_chat_tables
from storage.org_store import ensure_org_tables
from auth.routes import _ensure_users_table
from storage.dashboard_store import ensure_dashboard_table
from api.routes.dashboard.review_store import ensure_review_tables
from api.routes.notifications.store import ensure_notifications_table

def init_all_tables():
    print("Initializing main database connection pool...")
    pool_init_res = init_db_pool()
    if isinstance(pool_init_res, Exception):
        print(f"CRITICAL: Failed to initialize connection pool: {pool_init_res}")
        sys.exit(1)
    
    # 1. Registered Databases Table
    print("Ensuring 'registered_databases' table exists...")
    try:
        registry = DBRegistry()
        print(" -> 'registered_databases' table ensured.")
    except Exception as e:
        print(f" -> Failed to ensure 'registered_databases' table: {e}")
        traceback.print_exc()
        
    # 2. Chat Tables
    print("Ensuring chat tables exist...")
    try:
        ensure_chat_tables()
        print(" -> Chat tables ensured.")
    except Exception as e:
        print(f" -> Failed to ensure chat tables: {e}")
        traceback.print_exc()
    
    # 3. Org Tables
    print("Ensuring org tables exist...")
    try:
        ensure_org_tables()
        print(" -> Org tables ensured.")
    except Exception as e:
        print(f" -> Failed to ensure org tables: {e}")
        traceback.print_exc()
    
    # 4. Users Table
    print("Ensuring users table exists...")
    try:
        _ensure_users_table()
        print(" -> Users table ensured.")
    except Exception as e:
        print(f" -> Failed to ensure users table: {e}")
        traceback.print_exc()
        
    # 5. Dashboard Table
    print("Ensuring dashboard table exists...")
    try:
        ensure_dashboard_table()
        print(" -> Dashboard table ensured.")
    except Exception as e:
        print(f" -> Failed to ensure dashboard table: {e}")
        traceback.print_exc()
    
    # 6. Review Tables
    print("Ensuring review tables exist...")
    try:
        ensure_review_tables()
        print(" -> Review tables ensured.")
    except Exception as e:
        print(f" -> Failed to ensure review tables: {e}")
        traceback.print_exc()
    
    # 7. Notifications Table
    print("Ensuring notifications table exists...")
    try:
        ensure_notifications_table()
        print(" -> Notifications table ensured.")
    except Exception as e:
        print(f" -> Failed to ensure notifications table: {e}")
        traceback.print_exc()
    
    print("Database schema verification and initialization complete.")

if __name__ == "__main__":
    init_all_tables()
