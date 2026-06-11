import os
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import numpy as np
from sqlalchemy import create_engine, text

db_url      = r"postgresql+psycopg2://database_analytics_user:fqPBN3Zhpmg37TxVjacn2Qkq39VSi8fH@dpg-d8ekdreq1p3s739hpa8g-a.oregon-postgres.render.com:5432/database_analytics?sslmode=require"
sql         = r"""WITH ordered AS (\n    SELECT course_title, num_subscribers, price, subject, level,\n           ROW_NUMBER() OVER (ORDER BY num_subscribers DESC) AS rn\n    FROM public.udemy_online_education_courses_dataset\n  )\nSELECT course_title, num_subscribers, price, subject, level\nFROM ordered\nWHERE rn <= 10"""
output_path = r"storage/dashboard_scripts/arvya-39d3b2/dbd3af37-152d-4154-8927-89a5e4000750/top10_courses_table/output.html"
nbins       = 20
schema_name = r"public"

# --- component body ---
engine = create_engine(db_url)
with engine.connect() as conn:
    df = pd.read_sql(text(sql), conn)
engine.dispose()
display_df = df.head(500)
fig = go.Figure(data=[go.Table(
      header=dict(values=list(display_df.columns),
                  fill_color='#6366f1', font=dict(color='white', size=12),
                  align='left', height=32),
      cells=dict(values=[display_df[c].fillna('').astype(str).tolist() for c in display_df.columns],
                 fill_color=[['rgba(99,102,241,0.05)' if i % 2 == 0 else 'white'
                               for i in range(len(display_df))]],
                 align='left', height=28, font=dict(size=11))
    )])
fig.update_layout(margin=dict(l=5, r=5, t=5, b=5), autosize=True,
                  paper_bgcolor='rgba(0,0,0,0)',
                  font=dict(family='Inter, sans-serif', size=11, color='#374151'))
fig.write_html(output_path, include_plotlyjs='cdn', full_html=True,
               config={'responsive': True, 'displayModeBar': False})