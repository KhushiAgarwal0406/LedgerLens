# Architecture

```mermaid
flowchart LR
  subgraph Offline["Offline pipeline (scripts/bootstrap.py)"]
    GEN[generate_synthetic] --> SYN[(data/synthetic CSVs)]
    RAW[(Elliptic CSVs)] --> VAL[ml/elliptic.py validate]
    SYN --> FEAT[ml/features.py point-in-time]
    FEAT --> TRAIN[ml/train.py LR / RF / XGBoost]
    VAL --> TRAIN
    TRAIN --> ART[(artifacts/models: model.joblib + metrics.json)]
  end
  subgraph Load["Load + score"]
    SYN --> LDR[services/loader.py]
    VAL --> LDR
    LDR --> DB[(PostgreSQL)]
    LDR --> FS[(data/processed/*/features.parquet)]
    ART --> REG[ml_service.register_models]
    REG --> DB
    FS --> SCORE[ml_service.score_dataset + global SHAP]
    SCORE --> DB
  end
  subgraph API["FastAPI (app/main.py)"]
    R[routes/*] --> GS[graph_service: in-memory TransactionGraph]
    GS --> ALG[graph/algorithms.py + graph/tracing.py]
    R --> MLS[ml_service: models, SHAP, live scoring]
    R --> DB
    MLS --> FS
  end
  UI[React SPA] -->|/api JSON| R
```

## Layers

| Layer | Code | Responsibility |
|---|---|---|
| Graph engine | `app/graph/structures.py`, `algorithms.py`, `tracing.py`, `builder.py` | From-scratch directed multigraph and algorithms. No framework dependencies. |
| Data | `app/data/synthetic_generator.py`, `app/ml/elliptic.py` | Seeded synthetic AML generator; validated Elliptic loader. |
| ML | `app/ml/features.py`, `train.py`, `evaluate.py` | Point-in-time features, chronological training, evaluation. |
| Persistence | `app/models`, `migrations/` (Alembic), `app/database.py` | 8 tables; PostgreSQL in production, SQLite in fast tests. |
| Services | `app/services/loader.py`, `ml_service.py`, `graph_service.py` | Loading, model registry, batch scoring, SHAP, graph caching. |
| API | `app/routes/*`, `app/schemas`, `app/errors.py`, `app/deps.py` | REST endpoints, validation, error envelope, dataset/model resolution. |
| Frontend | `frontend/src` | React + TypeScript + Vite + Tailwind; React Router, React Query, Recharts, Cytoscape (fcose). |

## Data model

```mermaid
erDiagram
  datasets ||--o{ accounts : has
  datasets ||--o{ transactions : has
  datasets ||--o{ tx_flow_edges : has
  datasets ||--o{ model_versions : has
  datasets ||--o{ case_notes : has
  model_versions ||--o{ predictions : produces
  transactions ||--o{ predictions : scored_by
  predictions ||--o| explanations : explained_by
```

| Table | Key columns | Notes |
|---|---|---|
| `datasets` | `id` (synthetic / elliptic), `kind`, `disclaimer`, `manifest` | Every other table is keyed by `dataset_id`. |
| `accounts` | `(dataset_id, account_id)` unique, `account_type`, `opened_at`, `is_mule` | `is_mule` is generator ground truth, shown for evaluation, never a feature. |
| `transactions` | `(dataset_id, tx_id)` unique, `sender`, `receiver`, `amount`, `timestamp`, `time_step`, `label`, `pattern_type` | Elliptic rows are transaction nodes (no sender/receiver/amount). Indexed on step, sender, receiver, timestamp. |
| `tx_flow_edges` | `src_tx`, `dst_tx` | Elliptic directed flows. |
| `model_versions` | `algorithm`, `version`, `artifact_path`, `decision_threshold`, `metrics` (JSON), `global_importance`, `is_active` | `metrics` is exactly the evaluation output written by `train.py`. |
| `predictions` | `(model_version_id, transaction_id)` unique, `score`, `flagged`, `split` | Every transaction × every model. `split=train` marks in-sample scores. |
| `explanations` | `prediction_id` unique, `method`, `output_space`, `base_value`, `contributions` | Lazily computed SHAP cache. |
| `case_notes` | `subject_type`, `subject_id`, `status`, `body` | Analyst workflow. |

## Key design decisions

* **Feature store as Parquet, not rows.** Model inputs live in `data/processed/<dataset>/features.parquet`
  and are loaded once per process. Elliptic has 203k × 165 floats; storing them as JSON rows would
  bloat PostgreSQL and slow every load, while nothing queries features relationally.
* **In-memory graph per dataset.** Graph algorithms need adjacency lists, not SQL joins. The graph is
  built once from the database (≈0.5 s for 53k edges), cached per `(dataset, loaded_at)`, and risk maps
  are cached per model version. Reloading a dataset invalidates both.
* **Train/serve consistency.** `POST /fraud/score` computes features for a hypothetical transaction by
  running the *same* `build_features` on the sender's and receiver's history before the timestamp. A test
  checks that re-deriving stored transactions this way reproduces the training features exactly.
* **Honest model selection.** The active model is the one with the best *validation* PR-AUC; the test
  period never influences a choice. The threshold explorer recomputes metrics from stored validation
  predictions and reproduces the stored validation metrics exactly (tested).
* **Exact SHAP.** TreeExplainer for RF / XGBoost, LinearExplainer (training-period background) for logistic
  regression. Each explanation reports its output space (log-odds or probability) and an additivity check
  (`base + Σ contributions = model output`), which the tests verify for every model.
* **Datasets never mix.** All queries filter by `dataset_id`; a model id from the other dataset is rejected;
  the UI shows a SYNTHETIC / REAL badge and synthetic pages carry the disclaimer.
* **Logs without identifiers.** The access log records route templates only.

## Frontend structure

```
frontend/src
├── api/client.ts         typed fetch wrapper + ApiError (server error envelope)
├── lib/workspace.tsx     dataset + model selection (shared by every page)
├── lib/hooks.ts          useApi: React Query + workspace params
├── components/           Shell, CytoGraph, ShapWaterfall, TxDrawer, CaseNotes, ui primitives
└── pages/                one file per module (Dashboard, Transactions, Network, Detection,
                          Explain, Tracing, Accounts, AccountDetail, Analytics)
```

Pages are lazy-loaded; Cytoscape and Recharts are split into their own chunks.

## Testing

| Suite | Count | What it covers |
|---|---|---|
| `backend/tests/unit` (original) | 427 | graph algorithms vs NetworkX / brute force, generator, realism regressions, ML protocol |
| `backend/tests/unit/test_tracing.py` | 83 | temporal reach vs brute force, agreement with `earliest_arrival_path`, deep chains |
| `backend/tests/integration` | 39 | every API module, DB constraints, Alembic up/down, ML inference, SHAP additivity, Elliptic path on a format-only fixture, dataset isolation. Runs on SQLite and PostgreSQL. |
| `frontend/src/test` | 24 | formatters, API client, components, all seven modules with mocked API |
| `frontend/e2e` | 4 | Playwright against the real stack: all modules load, full investigator workflow, scoring, route comparison |
