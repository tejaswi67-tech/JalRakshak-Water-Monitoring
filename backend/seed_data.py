"""
seed_data.py
------------
One-shot setup for a demonstrable system:
  1. simulate 8 zones of hourly flow (with injected leaks),
  2. run the detection engine to populate leak_events,
  3. add a few sample citizen reports.
Run:  python seed_data.py
"""
import simulate
import detection as det
import database as db


def seed():
    gt = simulate.simulate()
    res = det.run_detection(persist_to_db=True)

    zids = {z["name"]: z["id"] for z in db.list_zones()}
    reports = [
        ("Z4 Singh Nagar", "Anitha", "3rd Cross, near park", "Water flowing on road all night."),
        ("Z6 Gunadala", "Suresh", "Bus-stand main line", "Low pressure and a wet patch on the pipeline."),
        ("Z1 Mylavaram North", "Lakshmi", "Ward 2 tap point", "Continuous drip from the public tap."),
    ]
    for zname, who, loc, desc in reports:
        db.add_report(zids[zname], who, loc, desc)

    n_detected = int(res["leak"].sum())
    print(f"Seeded: 8 zones, detection flagged {n_detected} leak(s), "
          f"{len(reports)} citizen reports added.")


if __name__ == "__main__":
    seed()
