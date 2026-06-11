import pandas as pd
import numpy as np
from sqlalchemy import create_engine, text

db_url      = r"mysql+mysqlconnector://avnadmin:AVNS_NXVry0cL24GSjZxRiBX@ mysql-1a731252-arvya-2737.l.aivencloud.com:23834/defaultdb"
output_path = r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/858ad4e6-8e03-456d-a084-7067f7bacca2/ship_mode_distribution/data.csv"
schema_name = r"defaultdb"

with open(r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/858ad4e6-8e03-456d-a084-7067f7bacca2/ship_mode_distribution/query.sql", encoding="utf-8") as _f:
    sql = _f.read()

# --- preprocessing body ---
engine = create_engine(db_url)
with engine.connect() as conn:
    df = pd.read_sql(text(sql), conn)
engine.dispose()
df['order_count'] = pd.to_numeric(df['order_count'], errors='coerce')
df['ship_mode'] = df['ship_mode'].fillna('Unknown').astype(str).str.strip()
df = df.dropna(subset=['order_count'])
df = df[df['order_count'] > 0]
df = df.drop_duplicates(subset=['ship_mode'])
df = df.sort_values('order_count', ascending=False)
df.to_csv(output_path, index=False)