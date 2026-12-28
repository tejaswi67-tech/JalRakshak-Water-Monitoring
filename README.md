# JalRakshak Web — Integrated Front-End + Back-End Application
### Water Supply Monitoring & Leakage Detection · Dept. of AI & DS, LBRCE, Mylavaram

This is the **full-stack** version of JalRakshak. The original was a single Streamlit
app; here the system is split into a proper **back-end REST API** and a separate
**front-end web application** that connects to it — the architecture asked for.

```
                 HTTP / JSON
  ┌────────────┐   fetch()    ┌─────────────────────────────┐
  │  Frontend  │ ───────────▶ │  Flask REST API (backend)   │
  │ HTML/CSS/JS│ ◀─────────── │  wraps the JalRakshak engine│
  └────────────┘   JSON       └─────────────┬───────────────┘
                                             │
                         ┌───────────────────┼───────────────────┐
                     database.py         detection.py         ml_leak.py
                     (SQLite)         (MNF + IsolationForest)  (ML benchmark)
```

The Flask app **serves both** the API and the static frontend, so the whole thing
runs as one process.

---

## 1. Run it

```bash
cd backend
pip install -r requirements.txt
python app.py
# open http://127.0.0.1:5000  in your browser
```

On first launch the backend auto-seeds simulated sensor data (8 zones × 30 days),
runs leak detection, and adds sample citizen reports.

## 2. Project structure

```
jalrakshak-web/
├── backend/
│   ├── app.py            # Flask REST API + serves the frontend
│   ├── database.py       # SQLite data-access layer
│   ├── detection.py      # MNF + Isolation Forest leak detection
│   ├── simulate.py       # synthetic sensor-data generator
│   ├── ml_leak.py        # supervised ML benchmark (feature engineering + models)
│   ├── seed_data.py      # one-shot setup
│   ├── requirements.txt
│   └── data/             # jalrakshak.db created here at runtime
└── frontend/
    ├── index.html        # single-page app shell
    ├── styles.css        # water-themed styling
    ├── charts.js         # dependency-free SVG charts (no CDN, offline-capable)
    └── app.js            # fetches the API and renders every view
```

## 3. REST API

| Method | Endpoint | Purpose |
|-------|----------|---------|
| GET  | `/api/overview` | KPIs, loss-by-zone, today's flow profile |
| GET  | `/api/zones` | list zones |
| GET  | `/api/zone/<id>/readings` | hourly flow + daily MNF + per-zone detection |
| GET  | `/api/detection` | run detection across all zones |
| GET  | `/api/leaks` | detected leak events |
| POST | `/api/leak/<id>/status` | update leak status (`In Progress` / `Repaired`) |
| GET  | `/api/reports` | list citizen reports |
| POST | `/api/reports` | file a citizen leak report |
| POST | `/api/report/<id>/status` | update report status |
| GET  | `/api/ml` | run the supervised ML benchmark (cached) |
| POST | `/api/seed` | re-simulate sensors and re-detect |

Responses are JSON. Because the frontend is served from the same origin, no CORS
configuration is needed.

## 4. Frontend

Vanilla HTML/CSS/JavaScript — **no build step and no external libraries**. Charts are
drawn as SVG in `charts.js`, so the app works offline once loaded. Six views:
Overview, Zone Monitoring, Leak Detection, ML Classifier, Citizen Reports, and
Reports & Impact.

## 5. Honesty note

Sensor flow is **simulated** with leaks injected at known times, so the detection and
ML results can be evaluated against ground truth. On the simulated data the Random
Forest reaches F1 ≈ 0.82; real-world performance needs a field pilot. The **resident
survey** that motivated the system is real.

## 6. Deployment

- **Local / offline:** SQLite + Flask need no server infrastructure.
- **Cloud:** deploy `backend/` on any host that runs Python (e.g., Render, Railway,
  PythonAnywhere, or a college server); serve behind gunicorn for production
  (`gunicorn app:app`).

---

*Community Service Project · Department of Artificial Intelligence & Data Science,
Lakireddy Bali Reddy College of Engineering, Mylavaram.*
