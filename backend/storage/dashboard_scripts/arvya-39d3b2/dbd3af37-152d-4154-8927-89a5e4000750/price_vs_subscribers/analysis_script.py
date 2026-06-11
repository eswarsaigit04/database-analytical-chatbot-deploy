import os
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import numpy as np
from sqlalchemy import create_engine, text

db_url      = r"postgresql+psycopg2://database_analytics_user:fqPBN3Zhpmg37TxVjacn2Qkq39VSi8fH@dpg-d8ekdreq1p3s739hpa8g-a.oregon-postgres.render.com:5432/database_analytics?sslmode=require"
output_path = r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/dbd3af37-152d-4154-8927-89a5e4000750/price_vs_subscribers/output.html"
nbins       = 20
schema_name = r"public"

with open(r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/dbd3af37-152d-4154-8927-89a5e4000750/price_vs_subscribers/query.sql", encoding="utf-8") as _f:
    sql = _f.read()

# --- component body ---
engine = create_engine(db_url)
with engine.connect() as conn:
    df = pd.read_sql(text(sql), conn)
engine.dispose()

df['price'] = pd.to_numeric(df['price'], errors='coerce')
df['num_subscribers'] = pd.to_numeric(df['num_subscribers'], errors='coerce')
df = df.dropna(subset=['price', 'num_subscribers'])
fig = px.scatter(df, x='price', y='num_subscribers', opacity=0.65,
                 labels={'price': 'Price', 'num_subscribers': 'Subscribers'},
                 color_discrete_sequence=['#6366f1'])
fig.update_traces(marker=dict(size=6))
fig.update_layout(margin=dict(l=15, r=15, t=15, b=15), autosize=True,
                  paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)',
                  font=dict(family='Inter, sans-serif', size=11, color='#374151'))
fig.update_xaxes(showgrid=True, gridcolor='rgba(0,0,0,0.06)', zeroline=False)
fig.update_yaxes(showgrid=True, gridcolor='rgba(0,0,0,0.06)', zeroline=False)
fig.write_html(output_path, include_plotlyjs='cdn', full_html=True,
               config={'responsive': True, 'displayModeBar': False})