# LedgerLens

**Explainable financial transaction intelligence for suspicious-activity detection and investigation.**

LedgerLens is a full-stack AML (anti-money-laundering) investigation prototype that combines transaction-level machine-learning scores with account-network analysis, transaction tracing, and SHAP-based explanations. It is designed to help an analyst move from an individual alert to the surrounding accounts, money flows, and model factors that contributed to a risk score.

> **Important data note:** The screenshots and model results currently shown in this repository use a generated synthetic AML dataset. They demonstrate the application workflow and validate the pipeline; they are **not evidence of real-world fraud-detection performance**. The project includes an ingestion path for the public Elliptic Bitcoin transaction dataset, but real-dataset benchmark results should only be reported after running that pipeline and reviewing its generated summaries.

## Product walkthrough

### Dashboard

The dashboard summarizes transaction activity, alert counts, alerted volume, labelled synthetic illicit activity, and risk-score patterns over time.

![LedgerLens dashboard](docs/screenshots/01-dashboard.png)

### Transaction monitoring

Search, filter, and sort transactions by identifiers, model decisions, ground-truth labels, transaction type, planted pattern, period, risk, date, and amount. Selecting a row opens its associated scores, inputs, and case notes.

![Transaction monitoring](docs/screenshots/02-transaction-monitoring.png)

### Network explorer

Explore account neighbourhoods and payment relationships. The graph view represents accounts as nodes and payments as directed edges, with risk-oriented visual encodings. The accompanying analyses surface connected components, strongly connected components, cycles, and planted transaction typologies such as fan-in, fan-out, layering chains, and round-trip patterns.

![Network explorer](docs/screenshots/03-network-explorer.png)

### Explainable AI

Inspect an individual transaction's model score and feature-level SHAP contributions. The interface presents a readable explanation alongside the contribution values so an analyst can see which inputs increased or decreased the score.

![Explainable AI](docs/screenshots/04-explainable-ai.png)

### Fraud detection engine

Compare Logistic Regression, Random Forest, and XGBoost; choose the active model; and score a new transaction using account-history features computed before the supplied transaction time. The selected model's explanation is displayed with the result.

![Fraud detection engine](docs/screenshots/05-fraud-detection-engine.png)

### Model analytics

Compare model metrics on the configured held-out synthetic test period and inspect precision-recall / ROC curves and performance over time. In the captured synthetic run, the interface reports:

| Model | Precision | Recall | F1 | ROC-AUC | PR-AUC |
|---|---:|---:|---:|---:|---:|
| Logistic Regression | 0.199 | 0.563 | 0.294 | 0.960 | 0.218 |
| Random Forest | 0.629 | 0.641 | 0.635 | 0.983 | 0.688 |
| XGBoost | 0.639 | 0.515 | 0.570 | 0.972 | 0.609 |

These are values from the displayed **synthetic** run only. The captured test period contains 9,686 labelled transactions, including 103 labelled-illicit transactions (1.06% prevalence). They should not be presented as real-world performance or compared with published benchmarks as if they came from the Elliptic dataset.

![Model analytics](docs/screenshots/06-model-analytics.png)

## Key capabilities

- **Transaction risk scoring:** Logistic Regression, Random Forest, and XGBoost predictions with validation-selected alert thresholds.
- **Explainability:** SHAP-based per-transaction feature contributions and human-readable explanations.
- **Graph investigation:** Account neighbourhood exploration and graph-structure analysis, including components, strongly connected components, cycles, and suspicious flow patterns.
- **Transaction tracing:** Forward and backward tracing of time-respecting money flows.
- **Monitoring and case workflow:** Searchable transaction monitoring, alert queues, account investigation, and case notes.
- **Model analytics:** Model comparison, precision-recall / ROC curves, and performance-over-time views.
- **Synthetic data generation:** Reproducible generated accounts and transactions for exercising the end-to-end workflow.
- **Elliptic dataset ingestion path:** Optional pipeline for the public Elliptic transaction dataset, with schema validation and separate local/all feature configurations.

## Architecture and technology

| Layer | Technologies |
|---|---|
| Frontend | React, TypeScript, Vite, Tailwind CSS, Recharts, Cytoscape |
| Backend API | Python, FastAPI, Pydantic, Uvicorn |
| Data and persistence | PostgreSQL 16, SQLAlchemy, Psycopg 3, Alembic |
| Machine learning | scikit-learn, XGBoost, SHAP, pandas, NumPy, PyArrow |
| Graph analysis | NetworkX and graph algorithms |
| Testing | pytest, Vitest, Playwright |

### High-level flow

```mermaid
flowchart TD
    A[Transaction data] --> B[Validation and feature engineering]
    B --> C[ML models: Logistic Regression, Random Forest, XGBoost]
    C --> D[Risk scores and alert thresholds]
    B --> E[Account and transaction graph]
    D --> F[FastAPI]
    E --> F
    C --> G[SHAP explanations]
    G --> F
    H[PostgreSQL] <--> F
    F <--> I[React + TypeScript dashboard]
    I --> J[Monitoring, network exploration, tracing and investigation]
```

## Local development

### Prerequisites

- Python 3.11 or newer (the development setup used Python 3.12)
- Node.js 22 or newer for the current frontend dependency set
- PostgreSQL 16
- Git

### 1. Clone the repository

```bash
git clone https://github.com/KhushiAgarwal0406/LedgerLens.git
cd LedgerLens
```

### 2. Create and activate a Python environment

```bash
conda create -n ledgerlens python=3.12 -y
conda activate ledgerlens
```

Alternatively, use `venv` if preferred.

### 3. Install backend dependencies

```bash
cd backend
pip install -r requirements.txt
```

If your platform encounters an optional XGBoost GPU/NCCL dependency issue, review the package installation output and install the compatible CPU wheel for your environment rather than assuming GPU support is required.

### 4. Configure PostgreSQL and environment variables

Create a PostgreSQL role and database (choose your own secure local password):

```bash
sudo -u postgres psql -c "CREATE USER ledgerlens WITH PASSWORD 'CHANGE_THIS_PASSWORD';"
sudo -u postgres psql -c "CREATE DATABASE ledgerlens OWNER ledgerlens;"
```

Create the backend environment file:

```bash
cp ../.env.example .env
```

Set `LEDGERLENS_DATABASE_URL` in `backend/.env` to your local PostgreSQL connection, for example:

```text
LEDGERLENS_DATABASE_URL=postgresql+psycopg://ledgerlens:CHANGE_THIS_PASSWORD@localhost:5432/ledgerlens
```

Do not commit `.env` or real credentials.

### 5. Bootstrap the database and synthetic dataset

From the `backend/` directory:

```bash
python -m scripts.bootstrap
```

The bootstrap process applies migrations, generates synthetic data when needed, trains missing models, loads the data, and scores transactions. It is designed to be idempotent; use `--retrain` when you intentionally want to force model training.

### 6. Start the API

Still from `backend/`:

```bash
uvicorn app.main:app --reload --port 8000
```

API documentation: <http://localhost:8000/docs>

### 7. Start the frontend

In a second terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open <http://localhost:5173>.

For the complete deployment notes, database test setup, Docker Compose option, and Elliptic dataset instructions, see [`docs/deployment.md`](docs/deployment.md).

## Tests

Run the backend test suite from `backend/`:

```bash
pytest
```

Run frontend unit tests from `frontend/`:

```bash
npm test
```

The deployment guide also documents PostgreSQL integration tests and Playwright end-to-end tests. These commands are provided as project test instructions; check the current environment and test output before reporting a test count or claiming a suite passes.

## Optional: run with the Elliptic dataset

The deployment guide describes how to provide the three public dataset files:

- `elliptic_txs_features.csv`
- `elliptic_txs_classes.csv`
- `elliptic_txs_edgelist.csv`

Then run the documented bootstrap command with `--skip-synthetic --elliptic <dataset-folder>`. Review the resulting files under `artifacts/models/elliptic_*/summary.json` before publishing any real-dataset metrics. Do not mix synthetic-run metrics with Elliptic benchmark results.

## Limitations and responsible use

- Risk scores are indicators for review, not findings that fraud occurred.
- The currently showcased data and metrics are synthetic and do not establish operational effectiveness.
- Model scores depend on the dataset, feature construction, validation protocol, and selected threshold.
- The deployment notes state that authentication is not implemented. Do not expose the application or case notes to untrusted users without adding authentication and appropriate access controls.
- Treat investigation outputs as decision support for qualified analysts, not as an automated enforcement decision.

## Repository structure

```text
LedgerLens/
├── backend/          # FastAPI application, ML pipeline, graph engine and tests
├── frontend/         # React + TypeScript application
├── data/             # Raw, processed and generated data locations
├── artifacts/        # Model artifact locations
├── docs/             # Deployment notes and screenshots
├── .env.example      # Environment variable template
├── docker-compose.yml
└── Dockerfile
```

## Author

**Khushi Agarwal**  
GitHub: [@KhushiAgarwal0406](https://github.com/KhushiAgarwal0406)

---

If you find the project interesting, feel free to explore the code and open an issue with feedback or suggestions.
