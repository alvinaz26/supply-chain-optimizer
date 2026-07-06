"""
model.py — the three-echelon semiconductor supply chain LP.

Flow of one commodity (thousand wafer-equivalents per month) through:

    wafer suppliers ──> fabs ──> assembly/test (OSAT) ──> end markets

Decision variables: how much to ship on every lane at every stage.
Objective: minimize total cost = production/processing at each node
+ shipping (distance x rate) on each lane.

Constraints:
  * supplier capacity        (can't ship more wafers than they make)
  * fab throughput           (can't process more than line capacity)
  * assembly throughput
  * flow conservation        (what enters a fab leaves it; same for OSAT)
  * market demand met exactly

Because this is a pure linear program (no integers), the CBC solver
also gives us shadow prices: the marginal cost of one more unit of
demand in each market — which markets are cheap to serve, which are
expensive.
"""

import pulp

from .distances import miles


def _lane_cost(src, dst, rate):
    """Cost per unit on a lane = source node's unit cost + freight."""
    return src["unit_cost"] + rate * miles(src["lat"], src["lon"], dst["lat"], dst["lon"])


def solve_network(suppliers, fabs, assemblies, markets, rate, demand_mult=1.0):
    """Solve the network. All node lists contain only ACTIVE nodes.
    Returns a dict with status, flows per stage, KPIs, and diagnostics."""

    demand = {m["id"]: m["demand"] * demand_mult for m in markets}
    total_demand = sum(demand.values())

    # Quick infeasibility pre-checks with human-readable reasons
    for stage_name, nodes in [("wafer supply", suppliers),
                              ("fab", fabs),
                              ("assembly", assemblies)]:
        cap = sum(n["capacity"] for n in nodes)
        if cap < total_demand:
            return {
                "status": "infeasible",
                "reason": (f"Total {stage_name} capacity ({cap:,.0f}k) is below "
                           f"total demand ({total_demand:,.0f}k). "
                           f"Add capacity or reduce demand."),
            }
    if not markets:
        return {"status": "empty", "reason": "No demand markets defined."}

    prob = pulp.LpProblem("semiconductor_network", pulp.LpMinimize)

    # ── Decision variables: one per lane per stage ──
    x = {(s["id"], f["id"]): pulp.LpVariable(f"x_{s['id']}_{f['id']}", lowBound=0)
         for s in suppliers for f in fabs}
    y = {(f["id"], a["id"]): pulp.LpVariable(f"y_{f['id']}_{a['id']}", lowBound=0)
         for f in fabs for a in assemblies}
    z = {(a["id"], m["id"]): pulp.LpVariable(f"z_{a['id']}_{m['id']}", lowBound=0)
         for a in assemblies for m in markets}

    # ── Objective: node costs + freight on every lane ──
    prob += (
        pulp.lpSum(x[s["id"], f["id"]] * _lane_cost(s, f, rate)
                   for s in suppliers for f in fabs)
        + pulp.lpSum(y[f["id"], a["id"]] * _lane_cost(f, a, rate)
                     for f in fabs for a in assemblies)
        + pulp.lpSum(z[a["id"], m["id"]] * _lane_cost(a, m, rate)
                     for a in assemblies for m in markets)
    )

    # ── Capacity constraints (named so we can read their duals for the
    #    expansion advisor: which capacity is worth expanding most?) ──
    cap_cons = {}
    for s in suppliers:
        name = f"cap_s_{s['id']}"
        prob += pulp.lpSum(x[s["id"], f["id"]] for f in fabs) <= s["capacity"], name
        cap_cons[name] = s["name"]
    for f in fabs:
        name = f"cap_f_{f['id']}"
        prob += pulp.lpSum(x[s["id"], f["id"]] for s in suppliers) <= f["capacity"], name
        cap_cons[name] = f["name"]
    for a in assemblies:
        name = f"cap_a_{a['id']}"
        prob += pulp.lpSum(y[f["id"], a["id"]] for f in fabs) <= a["capacity"], name
        cap_cons[name] = a["name"]

    # ── Flow conservation at intermediate stages ──
    for f in fabs:
        prob += (pulp.lpSum(x[s["id"], f["id"]] for s in suppliers)
                 == pulp.lpSum(y[f["id"], a["id"]] for a in assemblies))
    for a in assemblies:
        prob += (pulp.lpSum(y[f["id"], a["id"]] for f in fabs)
                 == pulp.lpSum(z[a["id"], m["id"]] for m in markets))

    # ── Demand constraints (named so we can read shadow prices) ──
    demand_cons = {}
    for m in markets:
        con = pulp.lpSum(z[a["id"], m["id"]] for a in assemblies) == demand[m["id"]]
        name = f"demand_{m['id']}"
        prob += con, name
        demand_cons[m["id"]] = name

    prob.solve(pulp.PULP_CBC_CMD(msg=0))

    if pulp.LpStatus[prob.status] != "Optimal":
        return {"status": "infeasible",
                "reason": "Solver could not find a feasible plan — likely a "
                          "disconnected or over-constrained network."}

    # ── Extract the solution ──
    def _flows(var_dict, srcs, dsts):
        out = []
        src_by_id = {n["id"]: n for n in srcs}
        dst_by_id = {n["id"]: n for n in dsts}
        for (sid, did), var in var_dict.items():
            qty = var.value() or 0
            if qty > 0.01:
                src, dst = src_by_id[sid], dst_by_id[did]
                out.append({
                    "from": src["name"], "to": dst["name"],
                    "from_lat": src["lat"], "from_lon": src["lon"],
                    "to_lat": dst["lat"], "to_lon": dst["lon"],
                    "qty": round(qty, 1),
                    "unit_cost": round(_lane_cost(src, dst, rate), 2),
                    "cost": round(qty * _lane_cost(src, dst, rate), 0),
                })
        return sorted(out, key=lambda r: -r["qty"])

    flows_sf = _flows(x, suppliers, fabs)
    flows_fa = _flows(y, fabs, assemblies)
    flows_am = _flows(z, assemblies, markets)

    # Node utilization (how much of each node's capacity the plan uses)
    def _utilization(nodes, var_dict, position):
        out = []
        for n in nodes:
            used = sum((v.value() or 0) for (a, b), v in var_dict.items()
                       if (a if position == 0 else b) == n["id"])
            out.append({"name": n["name"], "capacity": n["capacity"],
                        "used": round(used, 1),
                        "pct": round(used / n["capacity"] * 100) if n["capacity"] else 0})
        return out

    utilization = {
        "Wafer suppliers": _utilization(suppliers, x, 0),
        "Fabs": _utilization(fabs, x, 1),
        "Assembly / OSAT": _utilization(assemblies, y, 1),
    }

    # Shadow prices: marginal $ cost of one more unit of demand per market
    shadow = []
    for m in markets:
        con = prob.constraints.get(demand_cons[m["id"]])
        if con is not None and con.pi is not None:
            shadow.append({"market": m["name"], "price": round(con.pi, 2)})

    # Expansion advisor: duals on capacity constraints. For a binding
    # <= constraint in a min problem the dual is negative — its magnitude
    # is the $ saved per month for each extra unit of capacity there.
    expansion = []
    for name, node_name in cap_cons.items():
        con = prob.constraints.get(name)
        if con is not None and con.pi is not None and con.pi < -0.005:
            expansion.append({"node": node_name, "savings": round(-con.pi, 2)})
    expansion.sort(key=lambda r: -r["savings"])

    total_cost = round(pulp.value(prob.objective), 0)
    return {
        "status": "optimal",
        "total_cost": total_cost,
        "total_demand": round(total_demand, 0),
        "cost_per_unit": round(total_cost / total_demand, 2) if total_demand else 0,
        "flows": {"supplier_fab": flows_sf, "fab_assembly": flows_fa,
                  "assembly_market": flows_am},
        "utilization": utilization,
        "shadow_prices": sorted(shadow, key=lambda r: -r["price"]),
        "expansion": expansion[:5],
    }


# ── Stress testing ──────────────────────────────────────────────────────────

STRESS_SCENARIOS = [
    ("Baseline", None, 1.0),
    ("Taiwan offline", "Taiwan", 1.0),
    ("China offline", "China", 1.0),
    ("S. Korea offline", "S. Korea", 1.0),
    ("Japan offline", "Japan", 1.0),
    ("USA offline", "USA", 1.0),
    ("Demand surge +30%", None, 1.3),
]


def _drop_country(nodes, country):
    return [n for n in nodes if n["country"] != country]


def stress_test(suppliers, fabs, assemblies, markets, rate):
    """Run every disruption scenario and summarize the cost impact.
    Markets are never dropped — demand doesn't disappear when a
    producing region goes offline, which is exactly the problem."""
    rows = []
    baseline_cost = None
    for label, country, mult in STRESS_SCENARIOS:
        s, f, a = suppliers, fabs, assemblies
        if country:
            s, f, a = (_drop_country(s, country), _drop_country(f, country),
                       _drop_country(a, country))
        result = solve_network(s, f, a, markets, rate, demand_mult=mult)
        row = {"label": label, "status": result["status"]}
        if result["status"] == "optimal":
            row["cost"] = result["total_cost"]
            if baseline_cost is None and label == "Baseline":
                baseline_cost = result["total_cost"]
            if baseline_cost and label != "Baseline":
                row["delta_pct"] = round(
                    (result["total_cost"] - baseline_cost) / baseline_cost * 100, 1)
        else:
            row["reason"] = result.get("reason", "")
        rows.append(row)
    return rows
