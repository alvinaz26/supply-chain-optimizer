# Semiconductor Supply Chain Optimizer

A Flask web app that models the **global semiconductor supply chain as a
three-echelon linear program** and answers the question consultants get paid
to answer: *what happens to the cost of a chip when a region goes offline?*

```
wafer suppliers ──> fabs ──> assembly/test (OSAT) ──> end markets
 Shin-Etsu JP        TSMC TW      ASE TW                North America
 SUMCO JP            Samsung KR   Amkor KR              China
 GlobalWafers TW     SMIC CN      JCET CN               Europe
 Siltronic DE        Intel US     Penang MY             Japan
                     GloFo US     Amkor US
```

## What it does

- **Optimizes the network** — PuLP/CBC linear programming finds the cheapest
  way to route wafer-equivalents through every stage while respecting supplier
  capacity, fab throughput, assembly throughput, flow conservation, and demand
- **World flow map** — optimal shipments drawn on an interactive Plotly globe,
  line width = volume, color = stage
- **Geopolitical shock presets** — one click takes Taiwan (or China, Korea,
  Japan, the US) offline and re-optimizes; the cost delta vs. baseline is the
  price of that disruption
- **Stress-test report** — runs every shock scenario at once and produces the
  summary table: which disruptions cost 2%, which cost 15%, which are
  physically infeasible
- **Expansion advisor** — reads the LP's dual values on capacity constraints
  to rank which facility's expansion would save the most money per unit
- **Marginal cost by market** — shadow prices on demand constraints show what
  one more unit of demand costs to serve in each region
- **Fully editable network** — add/remove/toggle any node, change the freight
  rate, create scenarios from scratch; everything persists in SQLite
- **Interactive 3D industry map** — 26 real companies (ASML, TSMC, Shin-Etsu,
  Arm, SK Hynix...) as clickable spheres in a rotatable Three.js graph, with
  the supplier relationship written on every connecting line and a profile
  panel explaining why each player matters

## Findings from the sample network

Results from the seeded (illustrative) network:

| Scenario | Cost impact |
|---|---|
| Taiwan offline | **+14.5%** |
| China offline | +2.4% |
| S. Korea offline | +1.1% |
| USA offline | +0.0% — US fabs are too expensive to be used in the baseline plan |
| Japan offline | **Infeasible** — Japanese firms dominate raw wafer supply; demand physically cannot be met |
| Demand surge +30% | +31.5% |

The model independently rediscovers two real-world facts: the industry's
Taiwan concentration risk, and Japan's quiet chokehold on wafer production.

## Quick start

```bash
pip install -r requirements.txt
python app.py
```

Open **http://127.0.0.1:5001** — a sample global network is pre-loaded.
No API keys required; the CBC solver ships with PuLP and runs locally.

## The math

Pure linear program (no integers, no heuristics):

- **Variables** — shipment quantity on every lane at every stage
- **Objective** — minimize Σ (node processing cost + distance × freight rate) × quantity
- **Constraints** — capacity at every node, flow conservation at fabs and
  assembly (what enters must leave), demand met exactly
- Because the LP is continuous, CBC returns **dual values**: shadow prices on
  demand constraints (marginal cost per market) and on capacity constraints
  (marginal value of expansion) — the basis for the advisor features

## Project structure

```
supply-chain-optimizer/
├── app.py                 # Flask routes
├── optimizer/
│   ├── model.py           # LP formulation, solver, stress tests, duals
│   ├── distances.py       # haversine mileage between nodes
│   ├── db.py              # SQLite: scenarios + nodes, seeded sample network
│   └── charts.py          # Plotly world map + utilization bars
├── templates/             # Jinja2 pages (dark terminal theme)
└── static/style.css
```

## Honest limitations

- Capacities and costs are **illustrative**, not company disclosures — the
  structure is real, the numbers are representative
- Single commodity (wafer-equivalents); real chains have hundreds of SKUs
- Single period; no inventory, lead times, or ramp-up delays
- Freight is distance-linear; real rates depend on mode and volume
