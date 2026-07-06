"""
charts.py — Plotly figures: the world flow map and utilization bars.

Dark terminal theme matching the UI. Flow lines are colored by stage:
  blue   wafer suppliers -> fabs
  amber  fabs -> assembly
  green  assembly -> markets
Line width scales with shipment volume.
"""

import json

import plotly.graph_objects as go
import plotly.utils

BG = "rgba(0,0,0,0)"
TEXT = "#d1d4dc"
MUTED = "#787b86"
BLUE = "#2962ff"
GREEN = "#26a69a"
RED = "#ef5350"
AMBER = "#ff9800"

STAGE_COLORS = {"supplier_fab": BLUE, "fab_assembly": AMBER, "assembly_market": GREEN}
STAGE_LABELS = {"supplier_fab": "Wafers → Fab",
                "fab_assembly": "Fab → Assembly",
                "assembly_market": "Assembly → Market"}

LAYOUT = dict(
    paper_bgcolor=BG,
    font=dict(family="'Trebuchet MS', 'Segoe UI', sans-serif", size=12, color=TEXT),
    margin=dict(l=8, r=8, t=42, b=8),
    hoverlabel=dict(bgcolor="#1e222d", bordercolor="#2a2e39", font_color=TEXT),
    legend=dict(bgcolor="rgba(0,0,0,0)", orientation="h", y=-0.04),
)


def _to_json(fig):
    return json.dumps(fig, cls=plotly.utils.PlotlyJSONEncoder)


def network_map(suppliers, fabs, assemblies, markets, flows):
    """World map: nodes as stage-coded markers, optimal flows as lines."""
    fig = go.Figure()

    # ── Flow lines, one legend entry per stage ──
    max_qty = max((f["qty"] for stage in flows.values() for f in stage), default=1)
    for stage_key, stage_flows in flows.items():
        first = True
        for f in stage_flows:
            fig.add_trace(go.Scattergeo(
                lat=[f["from_lat"], f["to_lat"]],
                lon=[f["from_lon"], f["to_lon"]],
                mode="lines",
                line=dict(color=STAGE_COLORS[stage_key],
                          width=1 + (f["qty"] / max_qty) * 5),
                opacity=0.65,
                name=STAGE_LABELS[stage_key],
                legendgroup=stage_key,
                showlegend=first,
                hoverinfo="text",
                text=f"{f['from']} → {f['to']}<br>{f['qty']}k units · ${f['cost']:,.0f}",
            ))
            first = False

    # ── Node markers by stage ──
    def _markers(nodes, symbol, color, label, size=10):
        if not nodes:
            return
        fig.add_trace(go.Scattergeo(
            lat=[n["lat"] for n in nodes],
            lon=[n["lon"] for n in nodes],
            mode="markers",
            marker=dict(symbol=symbol, size=size, color=color,
                        line=dict(color="#131722", width=1)),
            name=label,
            hoverinfo="text",
            text=[f"{n['name']} — {label}" for n in nodes],
        ))

    _markers(suppliers, "square", BLUE, "Wafer supplier")
    _markers(fabs, "diamond", AMBER, "Fab", size=12)
    _markers(assemblies, "triangle-up", GREEN, "Assembly / OSAT", size=11)
    _markers(markets, "circle", RED, "Market", size=11)

    fig.update_layout(
        title="Optimal network flows",
        geo=dict(
            projection_type="natural earth",
            bgcolor=BG,
            showland=True, landcolor="#1e222d",
            showocean=True, oceancolor="#131722",
            showcountries=True, countrycolor="#2a2e39",
            coastlinecolor="#2a2e39",
            showframe=False,
        ),
        height=520,
        **LAYOUT,
    )
    return _to_json(fig)


def utilization_chart(utilization):
    """Stacked horizontal bars: used vs spare capacity for every node.
    A red bar means the node is maxed out — a bottleneck."""
    names, used, spare, colors = [], [], [], []
    for stage, nodes in utilization.items():
        for n in nodes:
            names.append(n["name"])
            used.append(n["used"])
            spare.append(max(n["capacity"] - n["used"], 0))
            colors.append(RED if n["pct"] >= 99 else BLUE)

    fig = go.Figure()
    fig.add_trace(go.Bar(y=names, x=used, orientation="h", name="Used",
                         marker_color=colors, marker_line_width=0))
    fig.add_trace(go.Bar(y=names, x=spare, orientation="h", name="Spare",
                         marker_color="#2a2e39", marker_line_width=0))
    fig.update_layout(
        title="Capacity utilization (red = bottleneck)",
        barmode="stack",
        xaxis=dict(gridcolor="#2a2e39", title="k units / month",
                   zerolinecolor="#2a2e39"),
        yaxis=dict(autorange="reversed"),
        height=max(320, 26 * len(names) + 130),
        **LAYOUT,
    )
    return _to_json(fig)
