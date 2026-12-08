# API reference

Base URL `http://localhost:8000/api`. Interactive docs: `http://localhost:8000/docs` (Swagger UI) and
`/redoc`. The machine-readable spec is [`openapi.json`](openapi.json), regenerated with
`python -m scripts.export_openapi`.

## Conventions

* **Dataset selection.** Every data endpoint takes `dataset=synthetic|elliptic` (default `synthetic`).
  Queries are always filtered by dataset; the two datasets never mix.
* **Model selection.** Endpoints that show risk take an optional `model_id`. Without it the dataset's
  *active* model is used (chosen by validation PR-AUC; changeable with `POST /models/{id}/activate`).
  A `model_id` from another dataset is rejected with `404 model_not_found`.
* **Scores vs labels.** `score` / `flagged` are model outputs (risk indicators). `label` is ground truth:
  `1` illicit, `0` licit, `-1` unknown (Elliptic). `split` says whether a score is in-sample (`train`).
* **Errors.** Every error uses one envelope:

  ```json
  {"error": {"code": "dataset_not_loaded", "message": "Dataset 'elliptic' is not loaded",
             "details": {"hint": "python -m scripts.bootstrap --elliptic /path/to/elliptic_bitcoin_dataset"}}}
  ```

  | Status | Codes |
  |---|---|
  | 400 | `no_accounts`, `not_applicable` (operation needs data the dataset does not have) |
  | 404 | `dataset_not_loaded`, `model_not_found`, `transaction_not_found`, `account_not_found`, `node_not_found`, `case_not_found` |
  | 409 | `no_model`, `not_scored`, `no_predictions` |
  | 422 | `validation_error` (with per-field `details`) |
  | 500 | `internal_error` (logged with the route template only) |

* **Privacy in logs.** The access log records the route template (`/api/accounts/{account_id}`), never
  concrete account or transaction ids.

## Endpoints by module

| Module | Endpoints |
|---|---|
| 1 Dashboard | `GET /dashboard` |
| 2 Transaction monitoring | `GET /transactions`, `GET /transactions/facets`, `GET /transactions/{tx_id}` |
| 3 Network explorer | `GET /graph/network`, `POST /graph/subgraph`, `GET /graph/stats`, `GET /graph/components`, `GET /graph/cycles`, `GET /graph/chains` |
| 4 Fraud detection engine | `GET /models`, `POST /models/{id}/activate`, `POST /fraud/score`, `GET /fraud/alerts`, `GET /analytics/threshold` |
| 5 Explainable AI | `GET /explanations/{tx_id}`, `GET /explanations/global` |
| 6 Transaction tracing | `GET /graph/trace`, `GET /graph/paths` |
| 7 Accounts & analytics | `GET /accounts`, `GET /accounts/{id}`, `GET /analytics/models`, `GET /analytics/patterns`, `GET /analytics/agreement`, `GET/POST/PATCH/DELETE /cases` |
| Meta | `GET /health`, `GET /datasets` |

## Examples

```bash
# highest-risk alerts in the held-out test period
curl 'localhost:8000/api/transactions?flagged=true&split=test&sort=score&order=desc&page_size=5'

# SHAP explanation of one transaction by XGBoost (model id from /api/models)
curl 'localhost:8000/api/explanations/TX000048735?model_id=3'

# score a hypothetical transaction (nothing is stored)
curl -X POST localhost:8000/api/fraud/score -H 'Content-Type: application/json' \
  -d '{"sender":"AC9132497749","receiver":"AC9268642201","amount":9850,"timestamp":"2025-03-20T02:40:00Z","tx_type":"transfer"}'

# where could money leaving an account have gone, in time order, within 3 hops?
curl 'localhost:8000/api/graph/trace?node=AC9132497749&direction=forward&max_hops=3'

# fewest-hop vs earliest-arrival vs most-suspicious route
curl 'localhost:8000/api/graph/paths?source=AC6342770056&target=AC4676562295'

# precision / recall at another threshold, recomputed on validation predictions
curl 'localhost:8000/api/analytics/threshold?value=0.4&split=val'
```

### `POST /fraud/score` body

| Field | Type | Rules |
|---|---|---|
| `sender`, `receiver` | string | 1–40 chars, must differ |
| `amount` | number | > 0, ≤ 1e9 |
| `timestamp` | ISO 8601 | features use only history strictly before it |
| `tx_type` | enum | `transfer`, `merchant_payment`, `payment`, `salary` |
| `explain_model_id` | int, optional | model whose SHAP explanation is returned (default: active) |

### `POST /cases` body

`{"subject_type": "account"|"transaction", "subject_id": "...", "body": "...", "status": "open"|"escalated"|"closed", "author": "analyst"}`.
The subject must exist in the dataset (`404` otherwise). `PATCH /cases/{id}` accepts `status` and/or `body`.

## Full endpoint index (generated)

<!-- endpoints:start -->
| Method | Path | Summary | Query parameters |
|---|---|---|---|
| GET | `/api/health` | Health |  |
| GET | `/api/datasets` | Datasets |  |
| GET | `/api/models` | Models | `dataset` |
| POST | `/api/models/{model_id}/activate` | Make a model the default for risk scores shown across the application. | `dataset` |
| GET | `/api/dashboard` | Dashboard | `dataset`, `model_id` |
| GET | `/api/transactions` | List Transactions | `q`, `account`, `min_score`, `max_score`, `flagged`, `label`, `tx_type`, `pattern_type`, `split`, `step_from`, `step_to`, `amount_min`, `amount_max`, `sort`, `order`, `page`, `page_size`, `dataset`, `model_id` |
| GET | `/api/transactions/facets` | Values available for the filter controls. | `dataset` |
| GET | `/api/transactions/{tx_id}` | Transaction Detail | `dataset`, `model_id` |
| GET | `/api/accounts` | List Accounts | `q`, `account_type`, `sort`, `page`, `page_size`, `dataset`, `model_id` |
| GET | `/api/accounts/{account_id}` | Account Detail | `dataset`, `model_id` |
| GET | `/api/graph/network` | Ego network (BFS layers, risk-prioritised truncation) around a node. | `center`, `depth`, `max_nodes`, `min_risk`, `dataset`, `model_id` |
| POST | `/api/graph/subgraph` | Induced subgraph for an explicit node set (e.g. a component or a chain). | `dataset`, `model_id` |
| GET | `/api/graph/stats` | Whole-graph structure: WCC, SCC (Tarjan), and cycle existence (three-colour DFS). | `dataset`, `model_id` |
| GET | `/api/graph/components` | Clusters of accounts. scope=flagged runs the algorithms on the subgraph of | `scope`, `kind`, `min_size`, `limit`, `dataset`, `model_id` |
| GET | `/api/graph/cycles` | Round-trips through `node`. temporal = every hop later in time (money really | `node`, `mode`, `max_length`, `window_days`, `limit`, `dataset`, `model_id` |
| GET | `/api/graph/chains` | Layering chains: funds passed on hop after hop, each soon after the last, | `node`, `min_hops`, `max_hops`, `amount_tolerance`, `max_gap_hours`, `min_amount`, `limit`, `dataset`, `model_id` |
| GET | `/api/graph/paths` | Three routes from source to target, side by side: | `source`, `target`, `start`, `dataset`, `model_id` |
| GET | `/api/graph/trace` | Follow the money: time-respecting reach from (forward) or to (backward) a node. | `node`, `direction`, `start`, `end`, `max_hops`, `limit`, `dataset`, `model_id` |
| POST | `/api/fraud/score` | Score a new (hypothetical) synthetic transaction with every registered model. | `dataset` |
| GET | `/api/explanations/global` | Mean |SHAP| per feature on a sample of the held-out test period. | `dataset`, `model_id` |
| GET | `/api/explanations/{tx_id}` | Explanation | `dataset`, `model_id` |
| GET | `/api/fraud/alerts` | Alert queue: flagged transactions, highest risk first, with their review status. | `split`, `limit`, `dataset`, `model_id` |
| GET | `/api/analytics/models` | Full evaluation output (curves, per-period metrics, importances) for every model. | `dataset` |
| GET | `/api/analytics/threshold` | Precision / recall / alert volume at an arbitrary threshold, recomputed from | `value`, `split`, `dataset`, `model_id` |
| GET | `/api/analytics/patterns` | Test-period recall per planted pattern type for every model (synthetic only). | `dataset` |
| GET | `/api/analytics/agreement` | How much the models agree on the test period: Spearman rank correlation and | `top_k`, `dataset` |
| GET | `/api/cases` | List Notes | `subject_type`, `subject_id`, `status`, `limit`, `dataset` |
| POST | `/api/cases` | Create Note | `dataset` |
| PATCH | `/api/cases/{note_id}` | Update Note | `dataset` |
| DELETE | `/api/cases/{note_id}` | Delete Note | `dataset` |
<!-- endpoints:end -->
