import pandas as pd
import numpy as np
from sqlalchemy import create_engine, text

db_url      = r"mysql+mysqlconnector://avnadmin:AVNS_NXVry0cL24GSjZxRiBX@ mysql-1a731252-arvya-2737.l.aivencloud.com:23834/defaultdb"
output_path = r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/858ad4e6-8e03-456d-a084-7067f7bacca2/avg_discount_over_time/data.csv"
schema_name = r"defaultdb"

with open(r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/858ad4e6-8e03-456d-a084-7067f7bacca2/avg_discount_over_time/query.sql", encoding="utf-8") as _f:
    sql = _f.read()

# --- preprocessing body ---
engine = create_engine(db_url)
with engine.connect() as conn:
    df = pd.read_sql(text(sql), conn)
engine.dispose()
df['monthly_avg_discount'] = pd.to_numeric(df['monthly_avg_discount'], errors='coerce')
df = df.dropna(subset=['order_month', 'monthly_avg_discount'])
df = df.sort_values('order_month')
df.to_csv(output_path, index=False)