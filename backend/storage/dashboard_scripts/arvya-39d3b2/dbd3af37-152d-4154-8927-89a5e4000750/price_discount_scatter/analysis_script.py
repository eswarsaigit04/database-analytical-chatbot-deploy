import pandas as pd
import numpy as np
from sqlalchemy import create_engine, text

db_url      = r"postgresql+psycopg2://database_analytics_user:fqPBN3Zhpmg37TxVjacn2Qkq39VSi8fH@dpg-d8ekdreq1p3s739hpa8g-a.oregon-postgres.render.com:5432/database_analytics?sslmode=require"
output_path = r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/dbd3af37-152d-4154-8927-89a5e4000750/price_discount_scatter/data.csv"
schema_name = r"public"

with open(r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/dbd3af37-152d-4154-8927-89a5e4000750/price_discount_scatter/query.sql", encoding="utf-8") as _f:
    sql = _f.read()

# --- preprocessing body ---
engine = create_engine(db_url)
with engine.connect() as conn:
    df = pd.read_sql(text(sql), conn)
engine.dispose()
df['discount'] = pd.to_numeric(df['discount'], errors='coerce')
df['price'] = pd.to_numeric(df['price'], errors='coerce')
df = df.dropna(subset=['discount', 'price'])
for _col in ['discount', 'price']:
    _lo, _hi = df[_col].quantile(0.01), df[_col].quantile(0.99)
    df = df[df[_col].between(_lo, _hi)]
df = df.sample(min(len(df), 2000), random_state=42) if len(df) > 2000 else df
df.to_csv(output_path, index=False)