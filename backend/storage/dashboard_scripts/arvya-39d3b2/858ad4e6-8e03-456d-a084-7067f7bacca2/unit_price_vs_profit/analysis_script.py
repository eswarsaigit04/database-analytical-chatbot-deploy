import pandas as pd
import numpy as np
from sqlalchemy import create_engine, text

db_url      = r"mysql+mysqlconnector://avnadmin:AVNS_NXVry0cL24GSjZxRiBX@ mysql-1a731252-arvya-2737.l.aivencloud.com:23834/defaultdb"
output_path = r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/858ad4e6-8e03-456d-a084-7067f7bacca2/unit_price_vs_profit/data.csv"
schema_name = r"defaultdb"

with open(r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/858ad4e6-8e03-456d-a084-7067f7bacca2/unit_price_vs_profit/query.sql", encoding="utf-8") as _f:
    sql = _f.read()

# --- preprocessing body ---
engine = create_engine(db_url)
with engine.connect() as conn:
    df = pd.read_sql(text(sql), conn)
engine.dispose()
df['unit_price'] = pd.to_numeric(df['unit_price'], errors='coerce')
df['profit_per_unit'] = pd.to_numeric(df['profit_per_unit'], errors='coerce')
df = df.dropna(subset=['unit_price', 'profit_per_unit'])
for _col in ['unit_price', 'profit_per_unit']:
    _lo, _hi = df[_col].quantile(0.01), df[_col].quantile(0.99)
    df = df[df[_col].between(_lo, _hi)]
df = df.sample(min(len(df), 2000), random_state=42) if len(df) > 2000 else df
df.to_csv(output_path, index=False)