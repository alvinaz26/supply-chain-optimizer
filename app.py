"""
Semiconductor Supply Chain Optimizer — Flask entry point.

Routes:
  /                          scenario list
  /scenario/<id>             the main view: network editor + optimal plan
                             query params: ?shock=Taiwan&mult=1.3
  /scenario/<id>/stress      full stress-test report (all shocks at once)
  POST /scenario/<id>/nodes  add a node
  POST /node/<id>/toggle     switch a node on/off
  POST /node/<id>/delete     remove a node
  POST /scenario/<id>/rate   update the freight rate

Run locally:
  pip install -r requirements.txt
  python app.py
"""

from flask import Flask, render_template, request, redirect, url_for, flash

from optimizer import db
from optimizer.model import solve_network, stress_test, STRESS_SCENARIOS
from optimizer import charts

app = Flask(__name__)
app.secret_key = "supply-chain-optimizer-dev"  # only used for flash messages

db.init_db()

# Countries offered as one-click shock presets
SHOCK_PRESETS = ["Taiwan", "China", "S. Korea", "Japan", "USA"]


@app.template_filter("money")
def money(value):
    """1234567 -> $1.2M"""
    if value is None:
        return "—"
    for threshold, suffix in [(1e9, "B"), (1e6, "M"), (1e3, "k")]:
        if abs(value) >= threshold:
            return f"${value / threshold:,.1f}{suffix}"
    return f"${value:,.0f}"


@app.route("/")
def home():
    return render_template("index.html", scenarios=db.list_scenarios())


@app.route("/map")
def chain_map():
    """Interactive 3D map of the industry's major players and links.
    All data is embedded in the template — no solver involved."""
    return render_template("chain_map.html")


@app.route("/new", methods=["POST"])
def new_scenario():
    name = request.form.get("name", "").strip() or "Untitled network"
    sid = db.create_scenario(name)
    return redirect(url_for("scenario", scenario_id=sid))


@app.route("/scenario/<int:scenario_id>")
def scenario(scenario_id):
    scn = db.get_scenario(scenario_id)
    if scn is None:
        flash("Scenario not found.")
        return redirect(url_for("home"))

    # What-if controls come in as query params so they're shareable links
    shock = request.args.get("shock") or None
    try:
        mult = float(request.args.get("mult", 1.0))
    except ValueError:
        mult = 1.0
    mult = max(0.1, min(mult, 3.0))

    # All nodes (for the editor tables) and active nodes (for the solver)
    all_nodes = {stage: db.get_nodes(scenario_id, stage) for stage in db.STAGES}

    def active(stage):
        nodes = [n for n in all_nodes[stage] if n["active"]]
        if shock and stage != "market":   # demand never disappears
            nodes = [n for n in nodes if n["country"] != shock]
        return nodes

    suppliers, fabs = active("supplier"), active("fab")
    assemblies, markets = active("assembly"), active("market")

    result = solve_network(suppliers, fabs, assemblies, markets,
                           scn["rate"], demand_mult=mult)

    # Baseline (no shock, mult=1) for the cost delta, only when needed
    baseline = None
    if result["status"] == "optimal" and (shock or mult != 1.0):
        base_result = solve_network(
            [n for n in all_nodes["supplier"] if n["active"]],
            [n for n in all_nodes["fab"] if n["active"]],
            [n for n in all_nodes["assembly"] if n["active"]],
            [n for n in all_nodes["market"] if n["active"]],
            scn["rate"], demand_mult=1.0)
        if base_result["status"] == "optimal":
            baseline = base_result["total_cost"]

    map_json = util_json = None
    if result["status"] == "optimal":
        map_json = charts.network_map(suppliers, fabs, assemblies, markets,
                                      result["flows"])
        util_json = charts.utilization_chart(result["utilization"])

    return render_template(
        "scenario.html",
        scn=scn, nodes=all_nodes, result=result,
        baseline=baseline, shock=shock, mult=mult,
        shock_presets=SHOCK_PRESETS,
        map_json=map_json, util_json=util_json,
    )


@app.route("/scenario/<int:scenario_id>/stress")
def stress(scenario_id):
    scn = db.get_scenario(scenario_id)
    if scn is None:
        return redirect(url_for("home"))

    rows = stress_test(
        db.get_nodes(scenario_id, "supplier", active_only=True),
        db.get_nodes(scenario_id, "fab", active_only=True),
        db.get_nodes(scenario_id, "assembly", active_only=True),
        db.get_nodes(scenario_id, "market", active_only=True),
        scn["rate"])
    return render_template("stress.html", scn=scn, rows=rows)


@app.route("/scenario/<int:scenario_id>/nodes", methods=["POST"])
def add_node(scenario_id):
    form = request.form
    try:
        db.add_node(
            scenario_id,
            stage=form["stage"],
            name=form["name"].strip(),
            country=form.get("country", "").strip(),
            lat=float(form["lat"]), lon=float(form["lon"]),
            capacity=float(form.get("capacity") or 0),
            demand=float(form.get("demand") or 0),
            unit_cost=float(form.get("unit_cost") or 0),
        )
    except (KeyError, ValueError):
        flash("Couldn't add node — check that lat/lon and numbers are valid.")
    return redirect(url_for("scenario", scenario_id=scenario_id))


@app.route("/node/<int:node_id>/toggle", methods=["POST"])
def toggle_node(node_id):
    db.toggle_node(node_id)
    return redirect(request.referrer or url_for("home"))


@app.route("/node/<int:node_id>/delete", methods=["POST"])
def delete_node(node_id):
    db.delete_node(node_id)
    return redirect(request.referrer or url_for("home"))


@app.route("/scenario/<int:scenario_id>/rate", methods=["POST"])
def set_rate(scenario_id):
    try:
        rate = float(request.form["rate"])
        db.set_rate(scenario_id, max(0.0, rate))
    except (KeyError, ValueError):
        flash("Invalid freight rate.")
    return redirect(url_for("scenario", scenario_id=scenario_id))


if __name__ == "__main__":
    app.run(debug=True, port=5001)
