import pandas as pd
import numpy as np
from sqlalchemy import create_engine, text

db_url      = r"postgresql+psycopg2://database_analytics_user:fqPBN3Zhpmg37TxVjacn2Qkq39VSi8fH@dpg-d8ekdreq1p3s739hpa8g-a.oregon-postgres.render.com:5432/database_analytics?sslmode=require"
output_path = r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/dbd3af37-152d-4154-8927-89a5e4000750/discount_by_category/data.csv"
schema_name = r"public"

with open(r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/dbd3af37-152d-4154-8927-89a5e4000750/discount_by_category/query.sql", encoding="utf-8") as _f:
    sql = _f.read()

# --- preprocessing body ---
engine = create_engine(db_url)
with engine.connect() as conn:
    df = pd.read_sql(text(sql), conn)
engine.dispose()
df['avg_discount'] = pd.to_numeric(df['avg_discount'], errors='coerce')
df['category'] = df['category'].fillna('').astype(str).str.strip()
df = df.dropna(subset=['avg_discount', 'category'])
df = df.drop_duplicates(subset=['category'])
df = df.sort_values('avg_discount', ascending=False).head(50)
df.to_csv(output_path, index=False)