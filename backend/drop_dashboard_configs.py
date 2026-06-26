"""
drop_dashboard_configs.py
=========================
One-time migration: drops the old dashboard_configs table.
All its data has been migrated to dashboard_llm_configs.verified_components.

Run from backend/ directory:
    python drop_dashboard_configs.py
"""

import os
import sys
import psycopg2
from dotenv import load_dotenv

load_dotenv()

DB_URL = os.getenv("DATABASE_URL")
if not DB_URL:
    print("ERROR: DATABASE_URL not set in .env")
    sys.exit(1)

try:
    conn = psycopg2.connect(DB_URL)
    conn.autocommit = True
    cur = conn.cursor()

    # Check if table still exists before attempting drop
    cur.execute("""
        SELECT EXISTS (
            SELECT 1 FROM information_schema.tables
            WHERE table_name = 'dashboard_configs'
        )
    """)
    exists = cur.fetchone()[0]

    if not exists:
        print("dashboard_configs does not exist — nothing to do.")
    else:
        cur.execute("DROP TABLE dashboard_configs")
        print("dashboard_configs dropped successfully. All old HTML data deleted.")

    cur.close()
    conn.close()

except Exception as e:
    print(f"ERROR: {e}")
    sys.exit(1)
