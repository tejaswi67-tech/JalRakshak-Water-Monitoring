"""
database.py
-----------
Data-access layer for JalRakshak — Water Supply Monitoring & Leakage
Detection System. All SQLite logic lives here, separated from the UI so it
can be unit-tested. Four tables:

  zones          - district metered areas (DMAs) / supply zones
  readings       - hourly flow readings per zone (litres/hour)
  leak_events    - leaks flagged by the detection engine
  citizen_reports- leaks reported by residents (closes the survey's reporting gap)

NOTE: sensor readings are SIMULATED for demonstration (see simulate.py). The
resident survey that motivates this system is real; the flow stream is synthetic
until real meters are deployed in a pilot.
"""
import sqlite3, os
from datetime import date

DB_PATH = os.path.join(os.path.dirname(__file__), "data", "jalrakshak.db")


def _connect():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    with _connect() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS zones (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            name          TEXT NOT NULL,
            locality_type TEXT NOT NULL,
            population    INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS readings (
            id       INTEGER PRIMARY KEY AUTOINCREMENT,
            zone_id  INTEGER NOT NULL,
            ts       TEXT NOT NULL,          -- ISO timestamp
            flow_lph REAL NOT NULL,          -- litres per hour
            FOREIGN KEY (zone_id) REFERENCES zones(id)
        );
        CREATE TABLE IF NOT EXISTS leak_events (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            zone_id     INTEGER NOT NULL,
            detected_on TEXT NOT NULL,
            est_start   TEXT,
            severity    TEXT,
            est_loss_lpd REAL,
            confidence  REAL,
            status      TEXT NOT NULL DEFAULT 'Open',
            FOREIGN KEY (zone_id) REFERENCES zones(id)
        );
        CREATE TABLE IF NOT EXISTS citizen_reports (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            zone_id     INTEGER NOT NULL,
            reporter    TEXT,
            location    TEXT,
            description TEXT,
            status      TEXT NOT NULL DEFAULT 'Open',
            filed_on    TEXT NOT NULL,
            resolved_on TEXT,
            FOREIGN KEY (zone_id) REFERENCES zones(id)
        );
        """)


# ---------------- zones ----------------
def add_zone(name, locality_type, population):
    with _connect() as c:
        cur = c.execute("INSERT INTO zones(name,locality_type,population) VALUES(?,?,?)",
                        (name, locality_type, int(population)))
        return cur.lastrowid


def list_zones():
    with _connect() as c:
        return [dict(r) for r in c.execute("SELECT * FROM zones ORDER BY id").fetchall()]


def zone_options():
    with _connect() as c:
        return {r["name"]: r["id"] for r in c.execute("SELECT id,name FROM zones ORDER BY name")}


# ---------------- readings ----------------
def bulk_add_readings(rows):
    """rows: iterable of (zone_id, ts_iso, flow_lph)."""
    with _connect() as c:
        c.executemany("INSERT INTO readings(zone_id,ts,flow_lph) VALUES(?,?,?)", rows)


def readings_df(zone_id=None):
    import pandas as pd
    with _connect() as c:
        q = "SELECT r.*, z.name AS zone_name FROM readings r JOIN zones z ON z.id=r.zone_id"
        params = ()
        if zone_id is not None:
            q += " WHERE zone_id=?"; params = (zone_id,)
        q += " ORDER BY ts"
        df = pd.read_sql_query(q, c, params=params)
    if not df.empty:
        df["ts"] = pd.to_datetime(df["ts"])
    return df


# ---------------- leak events ----------------
def clear_leaks():
    with _connect() as c:
        c.execute("DELETE FROM leak_events")


def add_leak(zone_id, detected_on, est_start, severity, est_loss_lpd, confidence):
    with _connect() as c:
        c.execute("""INSERT INTO leak_events
            (zone_id,detected_on,est_start,severity,est_loss_lpd,confidence)
            VALUES(?,?,?,?,?,?)""",
            (zone_id, detected_on, est_start, severity, float(est_loss_lpd), float(confidence)))


def list_leaks():
    with _connect() as c:
        return [dict(r) for r in c.execute("""
            SELECT l.*, z.name AS zone_name, z.locality_type
            FROM leak_events l JOIN zones z ON z.id=l.zone_id
            ORDER BY CASE l.status WHEN 'Open' THEN 0 ELSE 1 END, l.est_loss_lpd DESC
        """).fetchall()]


def set_leak_status(leak_id, status):
    with _connect() as c:
        c.execute("UPDATE leak_events SET status=? WHERE id=?", (status, int(leak_id)))


# ---------------- citizen reports ----------------
def add_report(zone_id, reporter, location, description):
    with _connect() as c:
        c.execute("""INSERT INTO citizen_reports(zone_id,reporter,location,description,filed_on)
                     VALUES(?,?,?,?,?)""",
                  (int(zone_id), reporter.strip(), location.strip(),
                   description.strip(), date.today().isoformat()))


def list_reports():
    with _connect() as c:
        return [dict(r) for r in c.execute("""
            SELECT cr.*, z.name AS zone_name FROM citizen_reports cr
            JOIN zones z ON z.id=cr.zone_id
            ORDER BY CASE cr.status WHEN 'Open' THEN 0 WHEN 'In Progress' THEN 1 ELSE 2 END,
                     cr.id DESC
        """).fetchall()]


def set_report_status(report_id, status):
    resolved = date.today().isoformat() if status == "Resolved" else None
    with _connect() as c:
        c.execute("UPDATE citizen_reports SET status=?, resolved_on=? WHERE id=?",
                  (status, resolved, int(report_id)))


def reset_db():
    with _connect() as c:
        c.executescript("""DROP TABLE IF EXISTS readings; DROP TABLE IF EXISTS leak_events;
                           DROP TABLE IF EXISTS citizen_reports; DROP TABLE IF EXISTS zones;""")
    init_db()
