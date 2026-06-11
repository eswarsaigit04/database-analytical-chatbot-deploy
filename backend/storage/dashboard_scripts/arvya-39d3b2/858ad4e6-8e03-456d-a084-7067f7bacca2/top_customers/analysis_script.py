import os
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import numpy as np
from sqlalchemy import create_engine, text

db_url      = r"mysql+mysqlconnector://avnadmin:AVNS_NXVry0cL24GSjZxRiBX@ mysql-1a731252-arvya-2737.l.aivencloud.com:23834/defaultdb"
output_path = r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/858ad4e6-8e03-456d-a084-7067f7bacca2/top_customers/output.html"
nbins       = 20
schema_name = r"defaultdb"

with open(r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/858ad4e6-8e03-456d-a084-7067f7bacca2/top_customers/query.sql", encoding="utf-8") as _f:
    sql = _f.read()

# --- component body ---
engine = create_engine(db_url)
with engine.connect() as conn:
    df = pd.read_sql(text(sql), conn)
engine.dispose()
for _c in df.columns:
    if pd.api.types.is_datetime64_any_dtype(df[_c]):
        df[_c] = df[_c].dt.strftime('%Y-%m-%d')
    elif pd.api.types.is_numeric_dtype(df[_c]):
        df[_c] = df[_c].round(2)
display_df = df.head(500)
if display_df.empty:
    fig = go.Figure()
    fig.update_layout(margin=dict(l=5,r=5,t=5,b=5), autosize=True,
                      paper_bgcolor='rgba(0,0,0,0)', font=dict(family='Inter, sans-serif', size=11, color='#374151'))
    fig.write_html(output_path, include_plotlyjs='cdn', full_html=True,
                   config={'responsive': True, 'displayModeBar': False})
else:
    fig = go.Figure(data=[go.Table(
        header=dict(values=list(display_df.columns),
                    fill_color='#6366f1', font=dict(color='white', size=12),
                    align='left', height=32),
        cells=dict(values=[display_df[c].fillna('').astype(str).tolist() for c in display_df.columns],
                   fill_color=[['rgba(99,102,241,0.05)' if i % 2 == 0 else 'white'
                                for i in range(len(display_df))]],
                   align='left', height=28, font=dict(size=11))
    )])
    fig.update_layout(margin=dict(l=5,r=5,t=5,b=5), autosize=True,
                      paper_bgcolor='rgba(0,0,0,0)',
                      font=dict(family='Inter, sans-serif', size=11, color='#374151'))
    fig.write_html(output_path, include_plotlyjs='cdn', full_html=True,
                   config={'responsive': True, 'displayModeBar': False})