# Deployment

## Option A: local development (WSL Ubuntu / Linux / macOS)

Requirements: Python 3.11+, Node 20+, PostgreSQL 16.

```bash
# 1. database
sudo apt install postgresql-16            # or use Docker: docker compose up -d db
sudo -u postgres psql -c "CREATE USER ledgerlens WITH PASSWORD 'ledgerlens';"
sudo -u postgres psql -c "CREATE DATABASE ledgerlens OWNER ledgerlens;"

# 2. backend
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp ../.env.example .env                    # adjust LEDGERLENS_DATABASE_URL if needed
python -m scripts.bootstrap                # migrate, generate, train, load, score (~3 min)
uvicorn app.main:app --reload --port 8000  # API + Swagger at http://localhost:8000/docs

# 3. frontend (second terminal)
cd frontend
npm ci
npm run dev                                # http://localhost:5173 (proxies /api to :8000)
```

`bootstrap` is idempotent: it only generates data or trains models when they are missing
(`--retrain` forces training) and reloads/rescores the database every time.

## Option B: Docker Compose (single command)

```bash
docker compose up --build      # http://localhost:8000 serves the built SPA and the API
```

The `app` container runs `scripts.bootstrap` on start, then uvicorn with two workers. `./data` and
`./artifacts` are mounted, so generated data and trained models survive restarts. PostgreSQL data is in
the `pgdata` volume.

> The Dockerfile and compose file were written for this release, but the image build could not be run in
> the environment where LedgerLens was developed: Docker Hub was not reachable from there.
> Everything the container runs (`bootstrap`, uvicorn, the static build) was run and tested directly.

## Adding the real Elliptic dataset

1. Download the Elliptic Bitcoin dataset (Kaggle: `ellipticco/elliptic-data-set`) and unzip it so the three
   files `elliptic_txs_features.csv`, `elliptic_txs_classes.csv`, `elliptic_txs_edgelist.csv` are in one folder.
2. Run `python -m scripts.bootstrap --skip-synthetic --elliptic /path/to/that/folder`.
   This validates the schema, trains LR / RF / XGBoost on both feature sets (`local` 93, `all` 165) with the
   fixed protocol (train steps 1–29, validation 30–34, test 35–49, unknown labels excluded), loads 203k
   transaction nodes and 234k flow edges, and scores everything.
3. In the UI, switch the dataset selector to **Elliptic (real)**. Those metrics are the benchmark results;
   copy them into the README only from `artifacts/models/elliptic_*/summary.json`.

With Docker: place the files in `./data/raw/elliptic` and run
`LEDGERLENS_BOOTSTRAP_ARGS="--elliptic /app/data/raw/elliptic" docker compose up --build`.

## Production notes

* Put the API behind a reverse proxy (TLS, gzip). Static assets under `/assets` are content-hashed and can
  be cached indefinitely.
* Set `LEDGERLENS_CORS_ORIGINS` to the real frontend origin, or serve the SPA from the API (as the Docker
  image does) and CORS is not needed.
* Each worker keeps its own in-memory graph and model cache (≈150 MB for the synthetic set, mostly the
  random forest). For Elliptic, budget roughly 1.5 GB per worker.
* Scoring is a batch job (`bootstrap`). Re-run it after retraining; the API picks up the new rows.
* No authentication is implemented. Add an auth proxy or FastAPI dependency before exposing case notes to
  more than one analyst.

## Running the tests

```bash
cd backend && pytest                                         # 549 tests, SQLite
LEDGERLENS_TEST_DATABASE_URL=postgresql+psycopg://ledgerlens:ledgerlens@localhost:5432/ledgerlens_test \
  pytest tests/integration                                   # same integration tests on PostgreSQL
cd ../frontend && npm test                                   # 24 Vitest tests
npx playwright install chromium && npm run e2e               # 4 E2E tests (backend must be running and bootstrapped)
```
