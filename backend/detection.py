"""
detection.py
------------
Leak-detection engine. Two complementary, interpretable methods operate on the
per-zone hourly flow signal:

1. Minimum Night Flow (MNF) analysis — a standard water-engineering technique.
   During 02:00–04:00 legitimate consumption is near zero, so a sustained rise
   in the night-time minimum flow indicates a leak. We learn each zone's baseline
   MNF from an initial clean window, then flag a persistent exceedance.

2. Unsupervised ML cross-check — an IsolationForest on daily MNF features flags
   zones whose night-flow behaviour is anomalous relative to the network.

The MNF rule is the primary detector (interpretable, gives leak start + volume);
the ML detector is a cross-check. Because leaks are injected at known times in
the simulation, we can EVALUATE detection (precision/recall, latency) honestly on
the synthetic scenario.
"""
import numpy as np
import pandas as pd
import database as db

NIGHT = (2, 3, 4)          # night-flow window (hours)
BASELINE_DAYS = 7          # clean window to learn each zone's baseline MNF
EXCEED_FACTOR = 1.4        # MNF must exceed baseline by this factor
PERSIST_DAYS = 2           # for at least this many consecutive days


def daily_mnf(zone_df):
    """Return a DataFrame indexed by date with the night-flow minimum (MNF)."""
    d = zone_df.copy()
    d["date"] = d["ts"].dt.date
    d["hour"] = d["ts"].dt.hour
    night = d[d["hour"].isin(NIGHT)]
    return night.groupby("date")["flow_lph"].min()


def detect_zone(zone_df):
    """Run MNF detection on one zone. Returns a dict describing the finding."""
    mnf = daily_mnf(zone_df)
    if len(mnf) <= BASELINE_DAYS:
        return {"leak": False}
    baseline = float(np.median(mnf.iloc[:BASELINE_DAYS]))
    threshold = baseline * EXCEED_FACTOR

    exceed = mnf > threshold
    # find a run of >= PERSIST_DAYS consecutive exceedances
    run = 0
    start_idx = None
    for i, v in enumerate(exceed.values):
        if v:
            run += 1
            if run == PERSIST_DAYS:
                start_idx = i - PERSIST_DAYS + 1
                break
        else:
            run = 0
    if start_idx is None:
        return {"leak": False, "baseline_mnf": round(baseline, 1)}

    est_start = list(mnf.index)[start_idx]
    recent_mnf = float(mnf.iloc[start_idx:].mean())
    excess_lph = max(0.0, recent_mnf - baseline)
    est_loss_lpd = excess_lph * 24.0
    ratio = recent_mnf / baseline if baseline > 0 else np.inf
    severity = "High" if ratio >= 2.5 else "Medium" if ratio >= 1.7 else "Low"
    confidence = float(min(0.99, 1 - np.exp(-(ratio - 1))))  # 0..1, grows with ratio
    return {
        "leak": True, "baseline_mnf": round(baseline, 1),
        "current_mnf": round(recent_mnf, 1), "est_start": str(est_start),
        "severity": severity, "est_loss_lpd": round(est_loss_lpd, 0),
        "confidence": round(confidence, 2),
    }


def ml_anomaly_flags():
    """IsolationForest cross-check on per-zone MNF features. Returns {zone_id: bool}."""
    try:
        from sklearn.ensemble import IsolationForest
    except Exception:
        return {}
    feats, ids = [], []
    for z in db.list_zones():
        mnf = daily_mnf(db.readings_df(z["id"]))
        if len(mnf) <= BASELINE_DAYS:
            continue
        base = np.median(mnf.iloc[:BASELINE_DAYS])
        late = np.median(mnf.iloc[BASELINE_DAYS:])
        feats.append([base, late, late - base, (late / base if base else 1)])
        ids.append(z["id"])
    if len(feats) < 3:
        return {}
    X = np.array(feats)
    model = IsolationForest(contamination=0.35, random_state=0).fit(X)
    pred = model.predict(X)   # -1 = anomaly
    return {zid: (p == -1) for zid, p in zip(ids, pred)}


def run_detection(persist_to_db=True):
    """Detect leaks across all zones; optionally store results. Returns a DataFrame."""
    from datetime import date
    ml = ml_anomaly_flags()
    if persist_to_db:
        db.clear_leaks()
    rows = []
    for z in db.list_zones():
        res = detect_zone(db.readings_df(z["id"]))
        flagged = bool(res.get("leak"))
        rows.append({
            "zone_id": z["id"], "zone": z["name"], "locality": z["locality_type"],
            "leak": flagged,
            "severity": res.get("severity", "-"),
            "est_start": res.get("est_start", "-"),
            "est_loss_lpd": res.get("est_loss_lpd", 0),
            "confidence": res.get("confidence", 0),
            "ml_anomaly": ml.get(z["id"], False),
        })
        if flagged and persist_to_db:
            db.add_leak(z["id"], date.today().isoformat(), res["est_start"],
                        res["severity"], res["est_loss_lpd"], res["confidence"])
    return pd.DataFrame(rows)


def evaluate(ground_truth):
    """Compare detection to injected ground truth. Returns metrics dict.
    ground_truth: {zone_id: leak_dict_or_None}."""
    res = run_detection(persist_to_db=False).set_index("zone_id")
    tp = fp = fn = tn = 0
    latencies = []
    for zid, leak in ground_truth.items():
        detected = bool(res.loc[zid, "leak"]) if zid in res.index else False
        actual = leak is not None
        if actual and detected:
            tp += 1
        elif actual and not detected:
            fn += 1
        elif not actual and detected:
            fp += 1
        else:
            tn += 1
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": round(precision, 2), "recall": round(recall, 2),
            "f1": round(f1, 2)}
