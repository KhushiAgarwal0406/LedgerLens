# LedgerLens

**Explainable financial fraud detection and transaction intelligence platform**

LedgerLens helps an analyst find suspicious transactions, trace how money moves between accounts, detect
networks of linked accounts, and see *why* a model gave a transaction its risk score.

![Dashboard](docs/screenshots/01-dashboard.png)

---

## Why

Rule engines and per-transaction classifiers look at payments one at a time. Laundering, however, is
*relational*: money is split across many accounts (fan-out), collected back (fan-in), passed along chains
(layering) or sent round in a loop (round-tripping). LedgerLens combines

1. **graph algorithms written from scratch** that make those structures visible and traceable, including
   time-respecting variants (money cannot travel backwards in time), and
2. **machine-learning risk scores** that are evaluated honestly on time-ordered data and explained
   feature by feature with exact SHAP values.

## The seven modules

| # | Module | What it does | Screenshot |
|---|---|---|---|
| 1 | Financial intelligence dashboard | KPIs, a day-by-day risk tape, alerts vs labelled illicit activity, score distribution, detection by planted pattern, top accounts, latest alerts | [01](docs/screenshots/01-dashboard.png) |
| 2 | Transaction monitoring | Search, filter (decision, ground truth, type, pattern, period, risk, days, amount), sort and paginate every transaction; detail drawer with all model scores, model inputs and case notes | [02](docs/screenshots/02-transaction-monitoring.png) |
| 3 | Network explorer | Cytoscape ego network with risk-prioritised truncation; clusters (WCC / Tarjan SCC on the alerted subgraph); time-respecting loops; layering chains; node and edge inspector | [03](docs/screenshots/03-network-explorer.png) |
| 4 | Fraud detection engine | Model registry with switchable active model; scoring sandbox for new transactions (point-in-time features + SHAP); threshold explorer on validation data; alert queue | [04](docs/screenshots/04-fraud-detection-engine.png) |
| 5 | Explainable AI | SHAP waterfall and generated explanation per transaction; caught / missed / false-alarm examples; cross-model comparison; global mean-SHAP importance | [05](docs/screenshots/05-explainable-ai.png) |
| 6 | Transaction tracing | Follow the money forward or backward in time, compared with plain BFS; three routes between two accounts: fewest hops, earliest arrival, most suspicious | [06](docs/screenshots/06-transaction-tracing.png), [06b](docs/screenshots/06b-route-comparison.png) |
| 7 | Account investigation and model analytics | Account profile, activity and risk over time, counterparties, one-hop graph, ground truth, case notes; model comparison, PR / ROC curves, per-period metrics, confusion matrices, SHAP vs built-in importance, recall by pattern, model agreement | [07](docs/screenshots/07-account-investigation.png), [07b](docs/screenshots/07b-model-analytics.png) |

Every chart, table and button is backed by the API and the database. Nothing in the UI is hard-coded.

## Two datasets, kept strictly apart

| | **Synthetic AML set** | **Elliptic (real)** |
|---|---|---|
| Source | `app/data/synthetic_generator.py` (seeded) | Public Elliptic Bitcoin dataset (Weber et al., 2019) |
| Graph | accounts = nodes, transactions = edges | transactions = nodes, BTC flows = edges |
| Amounts, timestamps, accounts | yes | no (165 anonymised features, 49 time steps) |
| Ground truth | complete, incl. pattern of each transaction | illicit / licit / **unknown** (~77% unknown) |
| Used for | the full investigation UI, readable explanations, algorithm tests | the ML benchmark reported as model performance |

Separate `datasets` rows, model registries and feature stores; every query is filtered by dataset; the UI
shows a **Synthetic** or **Real data** badge, and synthetic pages carry the disclaimer.

## Results

**Elliptic (real): not yet run.** The dataset could not be downloaded in the build environment. The full
path (validation, training on both feature sets, loading, scoring, API and UI) is implemented and tested on
a format-only fixture; one command runs it (see [Deployment](docs/deployment.md#adding-the-real-elliptic-dataset)).
No Elliptic numbers are claimed anywhere in this repository.

**Synthetic (pipeline check only, NOT real-world performance).** Seed 42, test days 76–90, 9,686
transactions, 103 illicit (prevalence 1.06%), thresholds chosen on validation:

| Model | Precision | Recall | F1 | ROC-AUC | PR-AUC |
|---|---|---|---|---|---|
| Logistic regression | 0.199 | 0.563 | 0.294 | 0.960 | 0.218 |
| **Random forest** (active: best validation PR-AUC) | 0.629 | 0.641 | 0.635 | 0.983 | 0.688 |
| XGBoost | 0.639 | 0.515 | 0.570 | 0.972 | 0.609 |

## Architecture

```mermaid
flowchart LR
  UI[React + TS + Vite<br/>Tailwind, React Query,<br/>Recharts, Cytoscape] -->|REST /api| API[FastAPI]
  API --> DB[(PostgreSQL<br/>8 tables, Alembic)]
  API --> G[In-memory TransactionGraph<br/>from-scratch algorithms]
  API --> ML[Model registry<br/>LR / RF / XGBoost + SHAP]
  ML --> FS[(Parquet feature store)]
  BOOT[scripts/bootstrap.py] --> DB
  BOOT --> ML
```

Details: [docs/architecture.md](docs/architecture.md) · API: [docs/api.md](docs/api.md) ·
Algorithms and complexity: [docs/algorithms.md](docs/algorithms.md) ·
ML protocol: [docs/methodology.md](docs/methodology.md)

## Graph algorithms

All are written from scratch in [`app/graph/algorithms.py`](backend/app/graph/algorithms.py) and
[`app/graph/tracing.py`](backend/app/graph/tracing.py). They are iterative, with no recursion limits, and
each docstring gives its complexity. NetworkX is used **only in tests**, as an independent oracle.

| Algorithm | Purpose | Time | Space |
|---|---|---|---|
| BFS reachability / min-hop path | who can money reach; fewest-hop route | O(V+E) | O(V) |
| Iterative DFS (pre-order) | branch-by-branch exploration | O(V+E) | O(V) |
| Weakly connected components | clusters of interacting accounts | O(V+E) | O(V) |
| Tarjan SCC (iterative) | groups where money can circulate | O(V+E) | O(V) |
| Three-colour DFS cycle check | does any loop exist (+ witness) | O(V+E) | O(V) |
| Bounded simple cycles (global / focused) | list structural loops ≤ k | O(V+E) + O(S·b^(k-1)) | O(k) |
| Temporal cycles | round-trips where every hop is later in time | O(D·b_t^(k-1)) | O(k) |
| Dijkstra (binary heap) | "most suspicious path" (cost 1 − risk) | O((V+E) log V) | O(V+E) |
| Earliest-arrival temporal path | time-respecting route between two accounts | O(E log E) | O(V+E) |
| Temporal reach, forward / backward | follow the money from / to one account | O(E log E) | O(V) |
| Layering-chain search | maximal pass-through chains | O(E·b^(d-1)), bounded | O(d) |
| Ego network with risk priority | bounded subgraph for visualisation | O(V'+E'+L log L) | O(V') |

**Why time matters:** from one synthetic account, plain BFS reaches about 1,470 accounts within 3 hops,
but only about 760 can actually have received its money in time order. The Tracing page shows both.

## ML methodology (summary)

* Chronological train / validation / test split; the test period is scored **once**.
* Unknown labels are excluded from fitting and evaluation, never treated as licit.
* Class imbalance is handled with class weights (`balanced`, `scale_pos_weight`), with no resampling across time.
* The decision threshold and the active model are chosen on validation.
* Reported metrics are precision, recall, F1, ROC-AUC, PR-AUC (with the prevalence baseline), the
  confusion matrix and per-period metrics. Accuracy is not a headline metric.
* Synthetic features are **point-in-time**; scoring a new transaction reuses the training feature code
  (tested to reproduce training features exactly).
* Exact SHAP (TreeExplainer / LinearExplainer); the written explanations are generated only from SHAP
  values, and additivity is tested for all three models.

## Quick start

```bash
# backend (PostgreSQL 16 running, database "ledgerlens"; see docs/deployment.md)
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m scripts.bootstrap          # migrate → generate → train → load → score (~3 min)
uvicorn app.main:app --reload        # http://localhost:8000/docs

# frontend
cd ../frontend && npm ci && npm run dev    # http://localhost:5173
```

Or `docker compose up --build` → http://localhost:8000 (see [deployment notes](docs/deployment.md)).

## Tests

| Suite | Tests | Command |
|---|---|---|
| Original core (graph, generator, ML protocol) | 427 | `cd backend && pytest tests/unit` |
| Temporal tracing (vs brute force) | 83 | included above |
| API / DB / ML / SHAP integration (SQLite **and** PostgreSQL) | 39 | `pytest tests/integration` |
| Frontend (Vitest + Testing Library, all 7 modules) | 24 | `cd frontend && npm test` |
| End-to-end (Playwright, real stack) | 4 | `npm run e2e` |

## Repository layout

```
ledgerlens/
├── backend/
│   ├── app/
│   │   ├── graph/        structures, algorithms, tracing, builder
│   │   ├── data/         synthetic_generator
│   │   ├── ml/           features, elliptic, train, evaluate
│   │   ├── models/       SQLAlchemy ORM (8 tables)
│   │   ├── schemas/      Pydantic request / response models
│   │   ├── services/     loader, ml_service (registry, scoring, SHAP), graph_service
│   │   ├── routes/       dashboard, transactions, accounts, graph, fraud, analytics, cases, meta
│   │   ├── config.py, database.py, deps.py, errors.py, main.py
│   ├── migrations/       Alembic
│   ├── scripts/          bootstrap, generate_synthetic, train_synthetic, train_elliptic, export_openapi
│   └── tests/            unit/ (510), integration/ (39)
├── frontend/
│   ├── src/              api, lib, components, pages, test
│   └── e2e/              Playwright
├── docs/                 architecture, api (+ openapi.json), algorithms, methodology, deployment,
│                         demo-script, HANDOFF, screenshots/
├── Dockerfile, docker-compose.yml, .env.example
├── data/                 synthetic/ (generated), raw/ (Elliptic, git-ignored)
└── artifacts/models/     trained models + metrics (git-ignored, rebuilt by bootstrap)
```

## Limitations

* Synthetic data is a simulation; its patterns are stylised and its scores say nothing about real fraud.
* Elliptic features are anonymised, so explanations on Elliptic can only cite positional feature names.
* Model scores are *risk indicators for review*, never determinations that fraud occurred.
* Scores on the training period are in-sample; the UI labels them.
* Structural cycle enumeration is exponential in the worst case; it is bounded by length, limit and an
  expansion budget, and reports when a result is truncated.
* There is no authentication; case notes assume a single trusted analyst.
