"""
simulate.py
-----------
Generate SIMULATED hourly water-flow data for demonstration.

Real distribution networks are metered per District Metered Area (DMA). Here we
synthesise a realistic diurnal flow signal for each zone and inject leaks into a
known subset, so the detection engine can be demonstrated and *evaluated against
ground truth*. This is clearly labelled synthetic data; it is not real sensor
telemetry.

Diurnal model: low demand overnight (the basis of Minimum Night Flow analysis),
morning and evening peaks, multiplicative noise. A leak is a step increase in the
baseline flow starting on a known day — most visible in the night-time minimum.
"""
import numpy as np
from datetime import datetime, timedelta
import database as db

RNG = np.random.default_rng(42)

# name, locality_type, population, injected_leak (None or dict)
ZONES = [
    ("Z1 Mylavaram North",   "Semi-Urban", 1800, {"start_day": 12, "lph": 320}),
    ("Z2 Mylavaram South",   "Semi-Urban", 1500, None),
    ("Z3 Vidyadharapuram",   "Urban",      2600, {"start_day": 8,  "lph": 500}),
    ("Z4 Singh Nagar",       "Urban",      2400, None),
    ("Z5 Vijayawada Rural",  "Rural",       900, {"start_day": 18, "lph": 180}),
    ("Z6 Gunadala",          "Urban",      2100, None),
    ("Z7 Kanuru",            "Semi-Urban", 1300, None),
    ("Z8 Poranki",           "Rural",      1000, None),
]

DAYS = 30
START = datetime(2026, 6, 1, 0, 0)


def _diurnal(hour):
    """Base demand multiplier by hour (0..1-ish), low at 2-4 AM."""
    # two Gaussian peaks (morning ~7, evening ~19) on a low baseline
    morning = np.exp(-((hour - 7) ** 2) / (2 * 2.0 ** 2))
    evening = np.exp(-((hour - 19) ** 2) / (2 * 2.5 ** 2))
    return 0.12 + 0.9 * morning + 0.8 * evening


def simulate():
    db.reset_db()
    ground_truth = {}
    for name, loc, pop, leak in ZONES:
        zid = db.add_zone(name, loc, pop)
        ground_truth[zid] = leak
        base = pop * 0.9          # scale flow with population
        rows = []
        t = START
        for d in range(DAYS):
            for h in range(24):
                demand = base * _diurnal(h)
                noise = RNG.normal(1.0, 0.08)          # 8% multiplicative noise
                flow = max(0.0, demand * noise)
                if leak and d >= leak["start_day"]:    # inject constant leak
                    flow += leak["lph"]
                rows.append((zid, t.isoformat(), round(flow, 1)))
                t += timedelta(hours=1)
        db.bulk_add_readings(rows)
    return ground_truth


if __name__ == "__main__":
    gt = simulate()
    n_leaks = sum(1 for v in gt.values() if v)
    print(f"Simulated {len(ZONES)} zones × {DAYS} days hourly. "
          f"Injected leaks in {n_leaks} zones (ground truth): "
          f"{[z for z,v in gt.items() if v]}")
