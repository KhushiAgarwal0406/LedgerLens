# Handoff: what is done, what is next

## Done (milestones M2, M4, M5-core, M6-partial)

| Area | State |
|---|---|
| Graph engine (structures, 12 algorithms, builders) | complete, tested against NetworkX / brute force |
| Synthetic AML generator v2 | complete, shortcut regression tests |
| Point-in-time features | complete, leakage tests |
| Elliptic loader + schema validation + training script | complete, tested on format-only fixtures |
| Training / evaluation (LR, RF; XGBoost path written) | complete for LR/RF; XGBoost untested (package unavailable) |
| Tests | 427 passing (`cd backend && pytest`) |

## Not started (requires package installs)

Order for the next session — each step ends with its tests green:

1. **M1 infrastructure**: `docker-compose.yml` (PostgreSQL 16), `.env.example`, `app/config.py`
   (pydantic-settings), `app/database.py`, FastAPI app with `/api/health`, CORS, logging (no account ids
   in logs), uniform error envelope.
2. **M3 data layer**: SQLAlchemy models (`datasets, accounts, transactions, tx_flow_edges, model_versions,
   predictions, explanations, case_notes`), Alembic migration, loaders for synthetic CSVs and Elliptic.
3. **XGBoost**: install, run `train_synthetic` + `train_elliptic` (both feature sets); record real metrics.
4. **Scoring + SHAP**: batch-score all transactions into `predictions`; `TreeExplainer` explanations,
   cached in `explanations`; plain-language text built only from SHAP values and `FEATURE_DESCRIPTIONS`.
5. **API routes**: dashboard, transactions (search/filter/sort/paginate), accounts, graph (network, neighbours,
   shortest path, temporal trace, components, cycles, chains), fraud (predict, explanation), analytics.
   Integration tests with `httpx`/TestClient against SQLite and PostgreSQL.
6. **Frontend**: Vite + React + TS + Tailwind, React Router, React Query, Recharts, Cytoscape (fcose),
   lucide-react. Seven pages; dataset switcher with SYNTHETIC/REAL badge.
7. **E2E**: Playwright workflows (open flagged tx → explanation → trace → account page → network).
8. **Docs**: screenshots, API reference, demo script, deployment notes.

## Resuming in a new chat

Upload `ledgerlens.zip` and say: *"Continue LedgerLens from docs/HANDOFF.md, step 1."*
The first action should be `cd backend && pytest` to confirm 427 passing tests.

## Moving to WSL Ubuntu

```bash
mkdir -p ~/projects && cd ~/projects
unzip /mnt/c/Users/<you>/Downloads/ledgerlens.zip     # creates ~/projects/ledgerlens (with git history)
cd ledgerlens/backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-core.txt
pytest
```

Keep the project under `~/projects` (Linux filesystem), not `/mnt/c`, for fast file access.
