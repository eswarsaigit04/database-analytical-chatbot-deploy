import os
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import numpy as np

df          = pd.read_csv(r"storage/dashboard_scripts/arvya-39d3b2/dbd3af37-152d-4154-8927-89a5e4000750/revenue_by_level/data.csv")
output_path = r"storage/dashboard_scripts/arvya-39d3b2/dbd3af37-152d-4154-8927-89a5e4000750/revenue_by_level/chart.html"
nbins       = 20

# --- chart body ---
df['level'] = df['level'].astype(str)
df['total_revenue'] = pd.to_numeric(df['total_revenue'], errors='coerce')
df = df.dropna(subset=['total_revenue']).sort_values('total_revenue', ascending=False)
fig = px.bar(df, x='level', y='total_revenue',
             labels={'level': 'Level', 'total_revenue': 'Total Revenue'},
             color_discrete_sequence=['#6366f1'])
fig.update_layout(margin=dict(l=15, r=15, t=15, b=15), autosize=True,
                  paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)',
                  font=dict(family='Inter, sans-serif', size=11, color='#374151'))
fig.update_xaxes(showgrid=True, gridcolor='rgba(0,0,0,0.06)', zeroline=False)
fig.update_yaxes(showgrid=True, gridcolor='rgba(0,0,0,0.06)', zeroline=False)
fig.write_html(output_path, include_plotlyjs='cdn', full_html=True,
               config={'responsive': True, 'displayModeBar': False})