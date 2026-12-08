"""ML inference, SHAP explanations, scoring of new transactions, analytics."""

from __future__ import annotations

import math

import numpy as np
import pytest
from sqlalchemy import select

from app.models import Explanation, ModelVersion, Prediction, Transaction
from app.services import ml_service
from tests.integration.conftest import ok


def _models(db):
    return list(db.scalars(select(ModelVersion).where(ModelVersion.dataset_id == "synthetic")))


def test_stored_predictions_equal_model_inference(db):
    X = ml_service.features("synthetic")
    for mv in _models(db):
        rows = db.execute(select(Transaction.tx_id, Transaction.time_step, Prediction.score, Prediction.flagged,
                                 Prediction.split)
                          .join(Prediction, Prediction.transaction_id == Transaction.id)
                          .where(Prediction.model_version_id == mv.id).limit(300)).all()
        proba = ml_service.load_model(mv).predict_proba(X.loc[[r.tx_id for r in rows], ml_service.feature_names(mv)])[:, 1]
        assert np.allclose(proba, [r.score for r in rows])
        assert all(r.flagged == (r.score >= mv.decision_threshold) for r in rows)
        assert all(r.split == ml_service.split_of(mv, r.time_step) for r in rows)


def test_every_transaction_scored_by_every_model(db):
    n_tx = len(db.execute(select(Transaction.id).where(Transaction.dataset_id == "synthetic")).all())
    for mv in _models(db):
        assert len(db.execute(select(Prediction.id).where(Prediction.model_version_id == mv.id)).all()) == n_tx


@pytest.mark.parametrize("algo", ["logistic_regression", "random_forest", "xgboost"])
def test_shap_additivity_and_text(client, db, algo):
    mv = next(m for m in _models(db) if m.algorithm == algo)
    tx = ok(client.get(f"/api/transactions?page_size=3&sort=score&split=test&model_id={mv.id}"))["items"]
    for t in tx:
        e = ok(client.get(f"/api/explanations/{t['tx_id']}?model_id={mv.id}"))
        total = e["additivity_check"]
        expected = math.log(e["score"] / (1 - e["score"])) if e["output_space"] == "log_odds" else e["score"]
        assert total == pytest.approx(expected, abs=1e-3), (algo, total, expected)
        assert e["method"] == ("LinearExplainer" if algo == "logistic_regression" else "TreeExplainer")
        cs = e["contributions"]
        assert len(cs) == 24 and [abs(c["shap"]) for c in cs] == sorted((abs(c["shap"]) for c in cs), reverse=True)
        top_up = next(c for c in cs if c["shap"] > 0)
        assert top_up["description"] in e["summary"]  # text built from SHAP values
        assert "not a finding that fraud occurred" in e["summary"]


def test_explanations_are_cached(client, db):
    t = ok(client.get("/api/transactions?page_size=1&sort=score&split=test"))["items"][0]
    a = ok(client.get(f"/api/explanations/{t['tx_id']}"))
    b = ok(client.get(f"/api/explanations/{t['tx_id']}"))
    assert a["contributions"] == b["contributions"]
    tx_pk = db.scalar(select(Transaction.id).where(Transaction.tx_id == t["tx_id"]))
    n = db.execute(select(Explanation.id).join(Prediction, Prediction.id == Explanation.prediction_id)
                   .where(Prediction.transaction_id == tx_pk, Prediction.model_version_id == a["model"]["id"])).all()
    assert len(n) == 1
    assert client.get("/api/explanations/TXNOPE").status_code == 404


def test_global_shap_importance(client):
    g = ok(client.get("/api/explanations/global"))
    f = g["features"]
    assert len(f) == 24 and f[0]["mean_abs_shap"] >= f[-1]["mean_abs_shap"] >= 0
    assert g["sample"]["split"] == "test"


def test_new_transaction_features_match_training_features(db):
    """Train/serve consistency: re-deriving an existing transaction's features from
    history gives exactly the stored (training) features."""
    X = ml_service.features("synthetic")
    rows = db.execute(select(Transaction).where(Transaction.dataset_id == "synthetic", Transaction.time_step > 20)
                      .order_by(Transaction.id).limit(40)).scalars().all()
    for t in rows[::8]:
        live = ml_service.features_for_new_transaction(db, "synthetic", t.sender, t.receiver, t.amount,
                                                      t.timestamp, t.tx_type)
        # same-timestamp transactions are not visible to each other in training either
        np.testing.assert_allclose(live.to_numpy()[0], X.loc[t.tx_id].to_numpy(), rtol=1e-9, atol=1e-9)


def test_score_endpoint(client, patterns):
    p = next(x for x in patterns if x["pattern_type"] == "fan_in")
    body = {"sender": p["accounts"][0], "receiver": p["accounts"][-1], "amount": 9800,
            "timestamp": "2025-02-10T02:30:00Z", "tx_type": "transfer"}
    r = ok(client.post("/api/fraud/score", json=body))
    assert len(r["scores"]) == 3 and all(0 <= s["score"] <= 1 for s in r["scores"])
    assert all(s["flagged"] == (s["score"] >= s["threshold"]) for s in r["scores"])
    feats = {c["feature"]: c for c in r["explanation"]["contributions"]}
    assert feats["near_threshold"]["value"] == 1.0 and feats["is_night"]["value"] == 1.0
    # an explicit model can be chosen for the explanation
    xgb = next(s for s in r["scores"] if s["algorithm"] == "xgboost")
    r2 = ok(client.post("/api/fraud/score", json={**body, "explain_model_id": xgb["model_id"]}))
    assert r2["explained_model_id"] == xgb["model_id"]
    for bad in ({**body, "receiver": body["sender"]}, {**body, "amount": -5}, {**body, "tx_type": "crypto"},
                {k: v for k, v in body.items() if k != "timestamp"}):
        rr = client.post("/api/fraud/score", json=bad)
        assert rr.status_code == 422 and rr.json()["error"]["code"] == "validation_error"


def test_alerts_queue(client):
    a = ok(client.get("/api/fraud/alerts?limit=20"))
    scores = [x["score"] for x in a["items"]]
    assert scores == sorted(scores, reverse=True)
    assert all(x["flagged"] and x["split"] == "test" for x in a["items"])


def test_threshold_endpoint_reproduces_stored_validation_metrics(client, db):
    for mv in _models(db):
        r = ok(client.get(f"/api/analytics/threshold?value={mv.decision_threshold}&split=val&model_id={mv.id}"))
        v = mv.metrics["validation"]
        assert r["n"] == v["n"] and r["positives"] == v["positives"]
        assert r["precision"] == pytest.approx(v["precision"]) and r["recall"] == pytest.approx(v["recall"])
        assert r["confusion_matrix"] == {k: v["confusion_matrix"][k] for k in ("tp", "fp", "fn", "tn")}
        assert len(r["sweep"]) == 50


def test_analytics_endpoints(client):
    m = ok(client.get("/api/analytics/models"))
    assert m["is_real"] is False and len(m["models"]) == 3
    for x in m["models"]:
        assert x["test_curves"]["pr"] and x["test_curves"]["roc"] and x["per_time_step"]
        assert x["split"]["test"][0] > x["split"]["val"][1]
    p = ok(client.get("/api/analytics/patterns"))
    for row in p["models"]:
        for v in row["by_pattern"].values():
            assert 0 <= v["detected"] <= v["n"]
    ag = ok(client.get("/api/analytics/agreement?top_k=50"))
    assert len(ag["pairs"]) == 3 and all(-1 <= x["spearman"] <= 1 for x in ag["pairs"])
