import os
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import numpy as np
from sqlalchemy import create_engine, text

db_url      = r"postgresql+psycopg2://database_analytics_user:fqPBN3Zhpmg37TxVjacn2Qkq39VSi8fH@dpg-d8ekdreq1p3s739hpa8g-a.oregon-postgres.render.com:5432/database_analytics?sslmode=require"
sql         = r"""SELECT DATE_TRUNC('quarter', published_timestamp)::DATE AS published_quarter, COUNT(*) AS new_courses\nFROM public.udemy_online_education_courses_dataset\nGROUP BY 1\nORDER BY 1"""
output_path = r"storage/dashboard_scripts/arvya-39d3b2/dbd3af37-152d-4154-8927-89a5e4000750/monthly_courses_line/output.html"
nbins       = 20
schema_name = r"public"

# --- component body ---
engine = create_engine(db_url)
with engine.connect() as conn:
    df = pd.read_sql(text(sql), conn)
engine.dispose()

df['published_quarter'] = pd.to_datetime(df['published_quarter'], errors='coerce')
df['new_courses'] = pd.to_numeric(df['new_courses'], errors='coerce')
df = df.dropna(subset=['published_quarter','new_courses']).sort_values('published_quarter')
fig = px.line(df, x='published_quarter', y='new_courses',
              labels={'published_quarter':'Published Quarter','new_courses':'New Courses'},
              color_discrete_sequence=['#6366f1'])
fig.update_traces(line=dict(width=2.5))
fig.update_layout(margin=dict(l=15, r=15, t=15, b=15), autosize=True,
                  paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)',
                  font=dict(family='Inter, sans-serif', size=11, color='#374151'))
fig.update_xaxes(showgrid=True, gridcolor='rgba(0,0,0,0.06)', zeroline=False)
fig.update_yaxes(showgrid=True, gridcolor='rgba(0,0,0,0.06)', zeroline=False)
fig.write_html(output_path, include_plotlyjs='cdn', full_html=True,
               config={'responsive': True, 'displayModeBar': False})