"""
db.py — SQLite persistence for scenarios and their network nodes.

One `nodes` table holds all four stages, distinguished by `stage`:
  supplier — wafer/raw-material producers (capacity, unit cost)
  fab      — wafer fabrication plants     (throughput, processing cost)
  assembly — assembly/test/packaging      (throughput, packaging cost)
  market   — end demand centers           (demand; unit_cost unused)

`country` powers the geopolitical shock presets ("Taiwan offline").
"""

import os
import sqlite3

DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "network.db")

STAGES = ["supplier", "fab", "assembly", "market"]


def _connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = _connect()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS scenarios (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            name       TEXT NOT NULL,
            rate       REAL DEFAULT 0.002,   -- freight $ per unit-mile
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS nodes (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            scenario_id INTEGER NOT NULL,
            stage       TEXT NOT NULL,       -- supplier / fab / assembly / market
            name        TEXT NOT NULL,
            country     TEXT,
            lat         REAL, lon REAL,
            capacity    REAL DEFAULT 0,      -- k units/month (markets: unused)
            demand      REAL DEFAULT 0,      -- k units/month (markets only)
            unit_cost   REAL DEFAULT 0,      -- $ per unit at this node
            active      INTEGER DEFAULT 1
        )
    """)
    conn.commit()
    conn.close()
    _seed_if_empty()


# ── Seed: an illustrative global semiconductor network ──────────────────────
# Capacities/costs are made-up but proportionally sensible. Units are
# thousand wafer-equivalents per month.

SAMPLE_NODES = [
    # stage, name, country, lat, lon, capacity, demand, unit_cost
    ("supplier", "Shin-Etsu (Japan)",        "Japan",    35.68, 139.69, 900, 0, 8.0),
    ("supplier", "SUMCO (Japan)",            "Japan",    33.25, 130.30, 700, 0, 8.5),
    ("supplier", "GlobalWafers (Taiwan)",    "Taiwan",   24.81, 120.97, 600, 0, 7.5),
    ("supplier", "Siltronic (Germany)",      "Germany",  48.14,  11.58, 400, 0, 9.5),

    ("fab", "TSMC Hsinchu (Taiwan)",         "Taiwan",   24.81, 120.97, 1100, 0, 40.0),
    ("fab", "Samsung Hwaseong (S. Korea)",   "S. Korea", 37.20, 127.00,  700, 0, 42.0),
    ("fab", "SMIC Shanghai (China)",         "China",    31.23, 121.47,  350, 0, 38.0),
    ("fab", "Intel Arizona (USA)",           "USA",      33.31, -111.94, 400, 0, 55.0),
    ("fab", "GlobalFoundries NY (USA)",      "USA",      42.96,  -73.80, 300, 0, 58.0),

    ("assembly", "ASE Kaohsiung (Taiwan)",   "Taiwan",   22.62, 120.31, 900, 0, 12.0),
    ("assembly", "Amkor Incheon (S. Korea)", "S. Korea", 37.46, 126.71, 500, 0, 13.0),
    ("assembly", "JCET Jiangyin (China)",    "China",    31.91, 120.26, 450, 0, 10.0),
    ("assembly", "OSAT Penang (Malaysia)",   "Malaysia",  5.41, 100.33, 500, 0, 11.0),
    ("assembly", "Amkor Arizona (USA)",      "USA",      33.45, -112.07, 250, 0, 16.0),

    ("market", "North America (Dallas hub)", "USA",      32.78,  -96.80, 0, 550, 0),
    ("market", "China (Shenzhen hub)",       "China",    22.54, 114.06, 0, 450, 0),
    ("market", "Europe (Frankfurt hub)",     "Germany",  50.11,   8.68, 0, 350, 0),
    ("market", "Japan (Tokyo hub)",          "Japan",    35.68, 139.69, 0, 150, 0),
]


def _seed_if_empty():
    conn = _connect()
    count = conn.execute("SELECT COUNT(*) FROM scenarios").fetchone()[0]
    if count == 0:
        cur = conn.execute(
            "INSERT INTO scenarios (name) VALUES (?)",
            ("Global Semiconductor Network",))
        sid = cur.lastrowid
        for stage, name, country, lat, lon, cap, dem, cost in SAMPLE_NODES:
            conn.execute("""
                INSERT INTO nodes (scenario_id, stage, name, country, lat, lon,
                                   capacity, demand, unit_cost)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (sid, stage, name, country, lat, lon, cap, dem, cost))
        conn.commit()
    conn.close()


# ── Scenario CRUD ───────────────────────────────────────────────────────────

def list_scenarios():
    conn = _connect()
    rows = conn.execute("""
        SELECT s.*, COUNT(n.id) AS node_count
        FROM scenarios s LEFT JOIN nodes n ON n.scenario_id = s.id
        GROUP BY s.id ORDER BY s.created_at DESC
    """).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_scenario(scenario_id):
    conn = _connect()
    row = conn.execute("SELECT * FROM scenarios WHERE id = ?", (scenario_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def create_scenario(name):
    conn = _connect()
    cur = conn.execute("INSERT INTO scenarios (name) VALUES (?)", (name,))
    conn.commit()
    sid = cur.lastrowid
    conn.close()
    return sid


def set_rate(scenario_id, rate):
    conn = _connect()
    conn.execute("UPDATE scenarios SET rate = ? WHERE id = ?", (rate, scenario_id))
    conn.commit()
    conn.close()


# ── Node CRUD ───────────────────────────────────────────────────────────────

def get_nodes(scenario_id, stage=None, active_only=False):
    conn = _connect()
    query = "SELECT * FROM nodes WHERE scenario_id = ?"
    params = [scenario_id]
    if stage:
        query += " AND stage = ?"
        params.append(stage)
    if active_only:
        query += " AND active = 1"
    query += " ORDER BY stage, name"
    rows = conn.execute(query, params).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def add_node(scenario_id, stage, name, country, lat, lon, capacity, demand, unit_cost):
    conn = _connect()
    conn.execute("""
        INSERT INTO nodes (scenario_id, stage, name, country, lat, lon,
                           capacity, demand, unit_cost)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (scenario_id, stage, name, country, lat, lon, capacity, demand, unit_cost))
    conn.commit()
    conn.close()


def delete_node(node_id):
    conn = _connect()
    conn.execute("DELETE FROM nodes WHERE id = ?", (node_id,))
    conn.commit()
    conn.close()


def toggle_node(node_id):
    conn = _connect()
    conn.execute("UPDATE nodes SET active = 1 - active WHERE id = ?", (node_id,))
    conn.commit()
    conn.close()
