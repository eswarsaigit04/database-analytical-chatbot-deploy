import pandas as pd
import numpy as np
from sqlalchemy import create_engine, text

db_url      = r"postgresql+psycopg2://database_analytics_user:fqPBN3Zhpmg37TxVjacn2Qkq39VSi8fH@dpg-d8ekdreq1p3s739hpa8g-a.oregon-postgres.render.com:5432/database_analytics?sslmode=require"
output_path = r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/dbd3af37-152d-4154-8927-89a5e4000750/stock_distribution/data.csv"
schema_name = r"public"

with open(r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/dbd3af37-152d-4154-8927-89a5e4000750/stock_distribution/query.sql", encoding="utf-8") as _f:
    sql = _f.read()

# --- preprocessing body ---
engine = create_engine(db_url)
with engine.connect() as conn:
    df = pd.read_sql(text(sql), conn)
engine.dispose()
df['count'] = pd.to_numeric(df['count'], errors='coerce')
df['stock'] = df['stock'].fillna('Unknown').astype(str).str.strip()
df = df.dropna(subset=['count'])
df = df[df['count'] > 0]
df = df.drop_duplicates(subset=['stock'])
df = df.sort_values('count', ascending=False)
df.to_csv(output_path, index=False)