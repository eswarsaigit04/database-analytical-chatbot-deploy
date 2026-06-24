import plotly.graph_objects as go

categories = [
    'Sales',
    'Profit',
    'Quality',
    'Growth',
    'Customer Satisfaction'
]

fig = go.Figure()

fig.add_trace(
    go.Scatterpolar(
        r=[85, 70, 80, 75, 90],
        theta=categories,
        fill='toself',
        name='2024'
    )
)

fig.add_trace(
    go.Scatterpolar(
        r=[90, 80, 85, 88, 92],
        theta=categories,
        fill='toself',
        name='2025'
    )
)

fig.update_layout(
    polar=dict(
        radialaxis=dict(
            visible=True,
            range=[0, 100]
        )
    ),
    showlegend=True,
    title='Year Comparison'
)

fig.show()