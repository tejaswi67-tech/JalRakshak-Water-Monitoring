"""
app.py — JalRakshak Web (Flask backend)
---------------------------------------
A REST API over the JalRakshak engine (database.py, detection.py, simulate.py,
ml_leak.py) that also serves the static HTML/CSS/JS frontend. One process runs
the whole integrated application.

Run:
    pip install -r requirements.txt
    python app.py          # -> http://127.0.0.1:5000

Sensor flow is simulated for demonstration (disclosed); the resident survey that
motivates the system is real.
"""
import os
from functools import lru_cache
from flask import Flask, jsonify, request, send_from_directory

import database as db
import detection as det
import simulate
import seed_data

FRONTEND_DIR = os.path.join(os.path.dirname(__file__), "..", "frontend")

app = Flask(__name__, static_folder=None)
db.init_db()


def ensure_seed():
    if not db.list_zones():
        seed_data.seed()


ensure_seed()


# ----------------------------- static frontend -----------------------------
@app.route("/")
def index():
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/<path:path>")
def static_files(path):
    return send_from_directory(FRONTEND_DIR, path)


# ----------------------------- API: overview -----------------------------
@app.route("/api/overview")
def api_overview():
    zones = db.list_zones()
    leaks = [l for l in db.list_leaks() if l["status"] == "Open"]
    reports = [r for r in db.list_reports() if r["status"] != "Resolved"]
    loss = sum(l["est_loss_lpd"] for l in leaks)

    # loss by zone (open leaks)
    loss_by_zone = [{"zone": l["zone_name"], "loss_kld": round(l["est_loss_lpd"] / 1000, 2)}
                    for l in sorted(leaks, key=lambda x: x["est_loss_lpd"], reverse=True)]

    # today's aggregate hourly flow profile
    rd = db.readings_df()
    profile = []
    if not rd.empty:
        last_day = rd["ts"].dt.date.max()
        day = rd[rd["ts"].dt.date == last_day]
        agg = day.groupby(day["ts"].dt.hour)["flow_lph"].sum()
        profile = [{"hour": int(h), "flow": round(float(v), 0)} for h, v in agg.items()]

    top = loss_by_zone[0] if loss_by_zone else None
    return jsonify({
        "kpis": {
            "zones": len(zones),
            "active_leaks": len(leaks),
            "water_lost_kld": round(loss / 1000, 1),
            "open_reports": len(reports),
        },
        "top_leak": top,
        "loss_by_zone": loss_by_zone,
        "flow_profile": profile,
    })


# ----------------------------- API: zones & monitoring -----------------------------
@app.route("/api/zones")
def api_zones():
    return jsonify(db.list_zones())


@app.route("/api/zone/<int:zone_id>/readings")
def api_zone_readings(zone_id):
    rd = db.readings_df(zone_id)
    if rd.empty:
        return jsonify({"series": [], "mnf": [], "detection": {"leak": False}})
    series = [{"ts": ts.isoformat(), "flow": round(float(f), 1)}
              for ts, f in zip(rd["ts"], rd["flow_lph"])]
    mnf = det.daily_mnf(rd)
    mnf_pts = [{"date": str(d), "mnf": round(float(v), 1)} for d, v in mnf.items()]
    res = det.detect_zone(rd)
    return jsonify({"series": series, "mnf": mnf_pts, "detection": res})


# ----------------------------- API: leak detection -----------------------------
@app.route("/api/detection")
def api_detection():
    res = det.run_detection(persist_to_db=True)
    rows = res.to_dict(orient="records")
    for r in rows:
        r["est_loss_kld"] = round(r["est_loss_lpd"] / 1000, 2)
    return jsonify(rows)


@app.route("/api/leaks")
def api_leaks():
    return jsonify(db.list_leaks())


@app.route("/api/leak/<int:leak_id>/status", methods=["POST"])
def api_leak_status(leak_id):
    status = (request.get_json(silent=True) or {}).get("status", "")
    if status not in ("Open", "In Progress", "Repaired"):
        return jsonify({"error": "invalid status"}), 400
    db.set_leak_status(leak_id, status)
    return jsonify({"ok": True})


# ----------------------------- API: citizen reports -----------------------------
@app.route("/api/reports", methods=["GET", "POST"])
def api_reports():
    if request.method == "POST":
        data = request.get_json(force=True)
        try:
            db.add_report(int(data["zone_id"]), data.get("reporter", "Anonymous"),
                          data.get("location", ""), data.get("description", ""))
        except Exception as e:
            return jsonify({"error": str(e)}), 400
        return jsonify({"ok": True})
    return jsonify(db.list_reports())


@app.route("/api/report/<int:report_id>/status", methods=["POST"])
def api_report_status(report_id):
    status = (request.get_json(silent=True) or {}).get("status", "")
    if status not in ("Open", "In Progress", "Resolved"):
        return jsonify({"error": "invalid status"}), 400
    db.set_report_status(report_id, status)
    return jsonify({"ok": True})


# ----------------------------- API: ML classifier -----------------------------
@lru_cache(maxsize=1)
def _ml_results():
    panel, gt = ml_leak_simulate()
    fe = ml_leak.build_features(panel, gt)
    out = ml_leak.benchmark(fe)
    res = out["results"].round(3)
    models = [{"model": idx,
               "precision": _num(row["precision"]), "recall": _num(row["recall"]),
               "f1": _num(row["f1"]), "roc_auc": _num(row["roc_auc"])}
              for idx, row in res.iterrows()]
    cm = out["cm"].tolist()
    imp = (out["importances"].round(3).to_dict() if out["importances"] is not None else {})
    return {
        "models": models,
        "best": out["best"],
        "cv_f1_mean": round(float(out["cv_f1"].mean()), 3),
        "cv_f1_std": round(float(out["cv_f1"].std()), 3),
        "confusion_matrix": cm,
        "feature_importance": [{"feature": k, "importance": float(v)}
                               for k, v in imp.items()],
        "n_samples": out["n_samples"],
        "pos_rate": round(out["pos_rate"], 3),
    }


import ml_leak


def ml_leak_simulate():
    return ml_leak.simulate_panel()


def _num(v):
    import math
    try:
        f = float(v)
        return None if math.isnan(f) else round(f, 3)
    except Exception:
        return None


@app.route("/api/ml")
def api_ml():
    return jsonify(_ml_results())


# ----------------------------- API: re-seed -----------------------------
@app.route("/api/seed", methods=["POST"])
def api_seed():
    seed_data.seed()
    _ml_results.cache_clear()
    return jsonify({"ok": True})


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)
