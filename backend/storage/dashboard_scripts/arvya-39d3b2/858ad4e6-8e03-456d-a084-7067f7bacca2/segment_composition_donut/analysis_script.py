import os
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import numpy as np
from sqlalchemy import create_engine, text

db_url      = r"mysql+mysqlconnector://avnadmin:AVNS_NXVry0cL24GSjZxRiBX@ mysql-1a731252-arvya-2737.l.aivencloud.com:23834/defaultdb"
output_path = r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/858ad4e6-8e03-456d-a084-7067f7bacca2/segment_composition_donut/output.html"
nbins       = 20
schema_name = r"defaultdb"

with open(r"C:/Users/info/Codes/AI/Database_Analytics/Database_Analytics_V1/backend/storage/dashboard_scripts/arvya-39d3b2/858ad4e6-8e03-456d-a084-7067f7bacca2/segment_composition_donut/query.sql", encoding="utf-8") as _f:
    sql = _f.read()

# --- component body ---
engine = create_engine(db_url)
with engine.connect() as conn:
    df = pd.read_sql(text(sql), conn)
engine.dispose()
df['order_count'] = pd.to_numeric(df['order_count'], errors='coerce')
df = df.dropna(subset=['order_count'])
fig = px.pie(df, names='segment', values='order_count',
             hole=0.45, color_discrete_sequence=px.colors.qualitative.Pastel)
fig.update_layout(margin=dict(l=15, r=15, t=15, b=15), autosize=True,
                  paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)',
                  font=dict(family='Inter, sans-serif', size=11, color='#374151'),
                  legend=dict(orientation='h', yanchor='bottom', y=-0.22,
                              xanchor='center', x=0.5, font=dict(size=10)))
fig.write_html(output_path, include_plotlyjs='cdn', full_html=True,
               config={'responsive': True, 'displayModeBar': False});