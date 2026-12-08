# Handoff

## Status: application complete

| Milestone | State |
|---|---|
| Graph engine (12 algorithms + temporal reach) | complete, tested against NetworkX / brute force |
| Synthetic AML generator v2, point-in-time features | complete |
| M1 infrastructure: config, DB, FastAPI app, CORS, logging, error envelope | complete |
| M3 data layer: 8 tables, Alembic migration `0001`, loaders (synthetic + Elliptic) | complete |
| XGBoost | trained; real synthetic metrics recorded (methodology §7) |
| Scoring + SHAP | batch predictions for every model; cached TreeExplainer / LinearExplainer explanations |
| API routes | 30 operations (see `docs/api.md`) |
| Frontend, 7 modules | complete (see `docs/screenshots`) |
| E2E | 4 Playwright workflows |
| Docs | README, architecture, API, algorithms, methodology, deployment, demo script |

Tests: backend 549 (427 original + 83 tracing + 39 integration on SQLite and PostgreSQL), frontend 24,
E2E 4.

## Open items

1. **Elliptic (real) results.** The dataset could not be downloaded in the build environment (Kaggle and
   PyG hosts blocked). The full path is implemented and tested on a format-only fixture. Run
   `python -m scripts.bootstrap --skip-synthetic --elliptic /path/to/elliptic_bitcoin_dataset`, then copy
   the numbers from `artifacts/models/elliptic_*/summary.json` into the README.
2. **Docker image build** not run in the build environment (Docker Hub blocked). The container steps were run directly.
3. Optional stretch goals: authentication for case notes; a GNN baseline (`requirements-gnn.txt`).

## Resuming

```bash
cd backend && pytest                      # 549 passing
python -m scripts.bootstrap               # rebuild DB, models, predictions
uvicorn app.main:app --reload
cd ../frontend && npm ci && npm run dev
```
