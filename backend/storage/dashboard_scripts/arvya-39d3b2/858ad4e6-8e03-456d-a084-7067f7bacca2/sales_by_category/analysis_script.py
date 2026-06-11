import os
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import numpy as np
from sqlalchemy import create_engine, text

db_url      = r"mysql+mysqlconnector://avnadmin:AVNS_NXVry0cL24GSjZxRiBX@ mysql-1a731252-arvya-2737.l.aivencloud.com:23834/defaultdb"
output_path = r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/858ad4e6-8e03-456d-a084-7067f7bacca2/sales_by_category/output.html"
nbins       = 20
schema_name = r"defaultdb"

with open(r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/858ad4e6-8e03-456d-a084-7067f7bacca2/sales_by_category/query.sql", encoding="utf-8") as _f:
    sql = _f.read()

# --- component body ---
engine = create_engine(db_url)
with engine.connect() as conn:
    df = pd.read_sql(text(sql), conn)
engine.dispose()
df['total_sales'] = pd.to_numeric(df['total_sales'], errors='coerce')
df['category'] = df['category'].fillna('').astype(str).str.strip()
df = df.dropna(subset=['total_sales', 'category'])
df = df.drop_duplicates(subset=['category'])
df = df.sort_values('total_sales', ascending=False).head(50)
if df.empty:
    fig = go.Figure()
    fig.update_layout(margin=dict(l=15,r=15,t=15,b=15), autosize=True, paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)', font=dict(family='Inter, sans-serif', size=11, color='#374151'))
    fig.write_html(output_path, include_plotlyjs='cdn', full_html=True, config={'responsive': True, 'displayModeBar': False})
else:
    fig = px.bar(df, x='category', y='total_sales', labels={'category': 'Category', 'total_sales': 'Total Sales'}, color_discrete_sequence=['#6366f1'])
    fig.update_layout(margin=dict(l=15,r=15,t=15,b=15), autosize=True,
                      paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)',
                      font=dict(family='Inter, sans-serif', size=11, color='#374151'))
    fig.update_xaxes(showgrid=True, gridcolor='rgba(0,0,0,0.06)', zeroline=False)
    fig.update_yaxes(showgrid=True, gridcolor='rgba(0,0,0,0.06)', zeroline=False)
    fig.write_html(output_path, include_plotlyjs='cdn', full_html=True,
                   config={'responsive': True, 'displayModeBar': False})