"""API integration: meta, dashboard, transactions, accounts, cases, errors."""

from __future__ import annotations

from sqlalchemy import func, or_, select

from app.models import Account, ModelVersion, Prediction, Transaction
from tests.integration.conftest import ok


# ------------------------------------------------------------------ meta
def test_health_and_datasets(client):
    h = ok(client.get("/api/health"))
    assert h["status"] == "ok" and "synthetic" in h["datasets"]
    ds = ok(client.get("/api/datasets"))
    syn = next(d for d in ds if d["id"] == "synthetic")
    assert syn["is_real"] is False and "SYNTHETIC" in syn["disclaimer"] and syn["graph_kind"] == "account"


def test_models_registered_with_best_validation_model_active(client, db):
    models = ok(client.get("/api/models"))
    assert {m["algorithm"] for m in models} == {"logistic_regression", "random_forest", "xgboost"}
    active = [m for m in models if m["is_active"]]
    assert len(active) == 1
    assert active[0]["validation"]["pr_auc"] == max(m["validation"]["pr_auc"] for m in models)
    for m in models:  # metrics come straight from evaluation output
        assert 0 <= m["test"]["precision"] <= 1 and m["feature_count"] == 24


def test_activate_switches_default_model(client):
    models = ok(client.get("/api/models"))
    original = next(m for m in models if m["is_active"])
    other = next(m for m in models if not m["is_active"])
    try:
        assert ok(client.post(f"/api/models/{other['id']}/activate"))["is_active"]
        dash = ok(client.get("/api/dashboard"))
        assert dash["model"]["id"] == other["id"]
        assert sum(m["is_active"] for m in ok(client.get("/api/models"))) == 1
    finally:
        ok(client.post(f"/api/models/{original['id']}/activate"))


def test_error_envelope(client):
    r = client.get("/api/dashboard?dataset=elliptic")
    assert r.status_code == 404 and r.json()["error"]["code"] == "dataset_not_loaded"
    assert "hint" in r.json()["error"]["details"]
    r = client.get("/api/dashboard?dataset=bogus")
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
    r = client.get("/api/transactions?page_size=1000")
    assert r.status_code == 422
    r = client.get("/api/transactions?sort=password")
    assert r.status_code == 422 and "sort" in r.json()["error"]["message"]
    r = client.get("/api/models/999/activate")  # wrong method (405), or 404 when the SPA fallback is mounted
    assert r.status_code in (404, 405) and "error" in r.json()
    r = client.get("/api/dashboard?model_id=9999")
    assert r.status_code == 404 and r.json()["error"]["code"] == "model_not_found"


# ------------------------------------------------------------------ dashboard
def test_dashboard_numbers_match_database(client, db):
    d = ok(client.get("/api/dashboard"))
    mid = d["model"]["id"]
    n_tx = db.scalar(select(func.count()).select_from(Transaction).where(Transaction.dataset_id == "synthetic"))
    n_ill = db.scalar(select(func.count()).select_from(Transaction).where(
        Transaction.dataset_id == "synthetic", Transaction.label == 1))
    n_flag = db.scalar(select(func.count()).select_from(Prediction).where(
        Prediction.model_version_id == mid, Prediction.flagged.is_(True)))
    k = d["kpis"]
    assert (k["transactions"], k["labelled_illicit"], k["flagged"]) == (n_tx, n_ill, n_flag)
    assert k["accounts"] == db.scalar(select(func.count()).select_from(Account))
    assert sum(x["count"] for x in d["daily"]) == n_tx
    assert sum(x["flagged"] for x in d["daily"]) == n_flag
    assert sum(b["count"] for b in d["risk_histogram"]) == n_tx
    assert sum(t["count"] for t in d["by_type"]) == n_tx
    assert all(a["flagged"] for a in d["recent_alerts"])
    assert d["top_accounts"] and d["top_accounts"][0]["flagged_tx"] >= d["top_accounts"][-1]["flagged_tx"]
    for p in d["patterns"]:
        assert 0 <= p["flagged"] <= p["transactions"]


# ------------------------------------------------------------------ transactions
def test_transactions_pagination_and_sorting(client):
    p1 = ok(client.get("/api/transactions?page_size=25&sort=score&order=desc"))
    p2 = ok(client.get("/api/transactions?page_size=25&page=2&sort=score&order=desc"))
    scores = [t["score"] for t in p1["items"] + p2["items"]]
    assert scores == sorted(scores, reverse=True)
    assert not {t["tx_id"] for t in p1["items"]} & {t["tx_id"] for t in p2["items"]}
    amounts = [t["amount"] for t in ok(client.get("/api/transactions?sort=amount&order=asc&page_size=50"))["items"]]
    assert amounts == sorted(amounts)


def test_transaction_filters(client, db):
    acct = db.scalar(select(Transaction.sender).where(Transaction.label == 1).limit(1))
    r = ok(client.get(f"/api/transactions?account={acct}&page_size=200"))
    expected = db.scalar(select(func.count()).select_from(Transaction).where(
        or_(Transaction.sender == acct, Transaction.receiver == acct)))
    assert r["total"] == expected
    assert all(acct in (t["sender"], t["receiver"]) for t in r["items"])
    r = ok(client.get("/api/transactions?flagged=true&label=0&split=test&page_size=200"))
    assert all(t["flagged"] and t["label"] == 0 and t["split"] == "test" for t in r["items"])
    r = ok(client.get("/api/transactions?min_score=0.5&tx_type=transfer&amount_min=1000"))
    assert all(t["score"] >= 0.5 and t["tx_type"] == "transfer" and t["amount"] >= 1000 for t in r["items"])
    r = ok(client.get("/api/transactions?pattern_type=cycle&step_from=1&step_to=20"))
    assert all(t["pattern_type"] == "cycle" and 1 <= t["time_step"] <= 20 for t in r["items"])
    assert client.get("/api/transactions?step_from=9&step_to=2").status_code == 422
    f = ok(client.get("/api/transactions/facets"))
    assert "transfer" in f["tx_types"] and "layering" in f["pattern_types"]


def test_transaction_detail(client):
    tx = ok(client.get("/api/transactions?page_size=1&sort=score"))["items"][0]
    d = ok(client.get(f"/api/transactions/{tx['tx_id']}"))
    assert d["transaction"]["tx_id"] == tx["tx_id"] and len(d["scores"]) == 3
    assert len(d["features"]) == 24 and all("description" in f for f in d["features"])
    assert d["in_sample"] == (tx["split"] == "train")
    r = client.get("/api/transactions/NOPE")
    assert r.status_code == 404 and r.json()["error"]["code"] == "transaction_not_found"


# ------------------------------------------------------------------ accounts
def test_accounts_list_and_detail(client, db):
    lst = ok(client.get("/api/accounts?sort=flagged&page_size=10"))
    assert lst["total"] == db.scalar(select(func.count()).select_from(Account))
    flagged = [a["flagged_tx"] for a in lst["items"]]
    assert flagged == sorted(flagged, reverse=True)
    acct = lst["items"][0]["account_id"]
    d = ok(client.get(f"/api/accounts/{acct}"))
    out_n = db.scalar(select(func.count()).select_from(Transaction).where(Transaction.sender == acct))
    in_n = db.scalar(select(func.count()).select_from(Transaction).where(Transaction.receiver == acct))
    assert (d["stats"]["out_count"], d["stats"]["in_count"]) == (out_n, in_n)
    assert d["stats"]["flagged_tx"] == lst["items"][0]["flagged_tx"]
    assert sum(t["count"] for t in d["timeline"]) == out_n + in_n
    assert d["counterparties"] and "account_type" in d["counterparties"][0]
    assert client.get("/api/accounts/ACNOPE").status_code == 404
    assert ok(client.get(f"/api/accounts?q={acct[:6]}"))["total"] >= 1


# ------------------------------------------------------------------ cases
def test_case_notes_crud(client):
    acct = ok(client.get("/api/accounts?page_size=1"))["items"][0]["account_id"]
    n = ok(client.post("/api/cases", json={"subject_type": "account", "subject_id": acct,
                                           "body": "Fan-in from 7 new accounts", "status": "open"}), 201)
    assert n["status"] == "open" and n["dataset_id"] == "synthetic"
    u = ok(client.patch(f"/api/cases/{n['id']}", json={"status": "escalated"}))
    assert u["status"] == "escalated" and u["body"] == n["body"]
    lst = ok(client.get(f"/api/cases?subject_type=account&subject_id={acct}"))
    assert any(x["id"] == n["id"] for x in lst)
    assert any(x["id"] == n["id"] for x in ok(client.get(f"/api/accounts/{acct}"))["case_notes"])
    assert any(x["id"] == n["id"] for x in ok(client.get("/api/cases?status=escalated")))
    assert client.patch(f"/api/cases/{n['id']}", json={}).status_code == 422
    assert client.patch(f"/api/cases/{n['id']}", json={"status": "bogus"}).status_code == 422
    assert client.delete(f"/api/cases/{n['id']}").status_code == 204
    assert client.delete(f"/api/cases/{n['id']}").status_code == 404
    r = client.post("/api/cases", json={"subject_type": "transaction", "subject_id": "TXNOPE", "body": "x"})
    assert r.status_code == 404 and r.json()["error"]["code"] == "transaction_not_found"
    assert client.post("/api/cases", json={"subject_type": "account", "subject_id": acct, "body": ""}).status_code == 422


def test_no_raw_ids_in_access_log(client, caplog):
    acct = ok(client.get("/api/accounts?page_size=1"))["items"][0]["account_id"]
    with caplog.at_level("INFO", logger="ledgerlens.request"):
        ok(client.get(f"/api/accounts/{acct}"))
    lines = [r.getMessage() for r in caplog.records if r.name == "ledgerlens.request"]
    assert lines and all(acct not in line for line in lines)
    assert any("/api/accounts/{account_id}" in line for line in lines)


def test_models_metrics_untouched_by_api(db):
    """Stored metrics are exactly what the evaluation wrote (no API-side rewriting)."""
    import json
    from pathlib import Path

    for mv in db.scalars(select(ModelVersion)):
        if mv.dataset_id != "synthetic":
            continue
        on_disk = json.loads((Path(mv.artifact_path).parent / "metrics.json").read_text())
        assert mv.metrics["test"]["f1"] == on_disk["test"]["f1"]
        assert mv.decision_threshold == on_disk["decision_threshold"]
