"""Database operations, Alembic migration, and the Elliptic integration path
(on a format-only fixture: random values, NOT real data)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.exc import IntegrityError

from app.models import Account, CaseNote, Dataset, Prediction, Transaction
from tests.integration.conftest import ok

TABLES = {"datasets", "accounts", "transactions", "tx_flow_edges", "model_versions", "predictions",
          "explanations", "case_notes"}


def test_alembic_migration_creates_schema(tmp_path):
    from alembic import command
    from alembic.config import Config

    url = f"sqlite:///{tmp_path / 'mig.db'}"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")
    insp = inspect(create_engine(url))
    assert TABLES <= set(insp.get_table_names())
    idx = {i["name"] for i in insp.get_indexes("transactions")}
    assert {"ix_tx_ds_step", "ix_tx_ds_sender", "ix_tx_ds_receiver"} <= idx
    command.downgrade(cfg, "base")
    assert not TABLES & set(inspect(create_engine(url)).get_table_names())


def test_unique_constraints(db):
    t = db.scalar(select(Transaction).limit(1))
    db.add(Transaction(dataset_id="synthetic", tx_id=t.tx_id, time_step=1, label=0))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()
    a = db.scalar(select(Account).limit(1))
    db.add(Account(dataset_id="synthetic", account_id=a.account_id))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_case_note_roundtrip(db):
    a = db.scalar(select(Account.account_id).limit(1))
    n = CaseNote(dataset_id="synthetic", subject_type="account", subject_id=a, body="note")
    db.add(n)
    db.commit()
    got = db.get(CaseNote, n.id)
    assert got.status == "open" and got.created_at is not None
    db.delete(got)
    db.commit()
    assert db.get(CaseNote, n.id) is None


def write_fake_elliptic(raw, seed=3):
    """Elliptic *format* only - random features, NOT the real dataset."""
    from app.ml import elliptic

    rng = np.random.default_rng(seed)
    n = 49 * 12
    ids = np.arange(5000, 5000 + n)
    steps = np.repeat(np.arange(1, 50), 12)
    labels = rng.choice(["1", "2", "unknown"], size=n, p=[0.2, 0.5, 0.3])
    X = rng.normal(size=(n, 165))
    X[:, 0] += (labels == "1") * 2.5
    df = pd.DataFrame(np.column_stack([ids, steps, X]))
    df[0], df[1] = df[0].astype(int), df[1].astype(int)
    raw.mkdir(parents=True, exist_ok=True)
    df.to_csv(raw / elliptic.FEATURES_FILE, header=False, index=False)
    pd.DataFrame({"txId": ids, "class": labels}).to_csv(raw / elliptic.CLASSES_FILE, index=False)
    same_step = [(a, b) for a, b in zip(ids[:-1], ids[1:]) if (a - 5000) // 12 == (b - 5000) // 12]
    pd.DataFrame(same_step, columns=["txId1", "txId2"]).to_csv(raw / elliptic.EDGES_FILE, index=False)
    return ids, labels


@pytest.fixture(scope="module")
def elliptic_loaded(env, client):
    from app import database
    from app.services import graph_service, loader, ml_service
    from scripts.train_elliptic import run

    raw = env["root"] / "elliptic_fixture"
    ids, labels = write_fake_elliptic(raw)
    run(raw, env["artifacts"], "local", algorithms=["logistic_regression", "xgboost"])
    with database.session_factory()() as db:
        before = db.scalar(select(func.count()).select_from(Transaction).where(Transaction.dataset_id == "synthetic"))
        loader.load_elliptic(db, raw)
        ml_service.register_models(db, "elliptic")
        ml_service.score_dataset(db, "elliptic", global_sample=30)
    yield {"ids": ids, "labels": labels, "synthetic_before": before}
    with database.session_factory()() as db:  # leave the shared DB as other tests expect
        loader._reset(db, "elliptic")
        db.commit()
    graph_service.clear()


def test_elliptic_dataset_is_separate_and_marked_real(client, db, elliptic_loaded):
    ds = {d["id"]: d for d in ok(client.get("/api/datasets"))}
    assert ds["elliptic"]["is_real"] and ds["elliptic"]["graph_kind"] == "transaction-flow"
    assert ds["elliptic"]["disclaimer"] is None and ds["synthetic"]["is_real"] is False
    assert db.scalar(select(func.count()).select_from(Transaction).where(
        Transaction.dataset_id == "synthetic")) == elliptic_loaded["synthetic_before"]
    # models are registered per dataset, never across
    syn = {m["id"] for m in ok(client.get("/api/models?dataset=synthetic"))}
    ell = ok(client.get("/api/models?dataset=elliptic"))
    assert ell and not syn & {m["id"] for m in ell}
    assert all(m["feature_count"] == 93 for m in ell)
    r = client.get(f"/api/dashboard?dataset=elliptic&model_id={min(syn)}")
    assert r.status_code == 404 and r.json()["error"]["code"] == "model_not_found"


def test_elliptic_unknown_labels_kept_and_scored(client, db, elliptic_loaded):
    unknown = int((elliptic_loaded["labels"] == "unknown").sum())
    d = ok(client.get("/api/dashboard?dataset=elliptic"))
    assert d["kpis"]["unknown_labels"] == unknown and d["kpis"]["accounts"] == 0
    r = ok(client.get("/api/transactions?dataset=elliptic&label=-1&page_size=5"))
    assert r["total"] == unknown and all(t["score"] is not None for t in r["items"])
    # evaluation metrics exclude unknowns
    th = ok(client.get(f"/api/analytics/threshold?dataset=elliptic&value=0.5&split=test"))
    assert th["n"] == int(((elliptic_loaded["labels"] != "unknown")
                           & (np.repeat(np.arange(1, 50), 12) >= 35)).sum())


def test_elliptic_graph_and_explanations(client, elliptic_loaded):
    center = str(elliptic_loaded["ids"][100])
    n = ok(client.get(f"/api/graph/network?dataset=elliptic&center={center}&depth=2"))
    assert n["nodes"][0]["id"] == center and n["nodes"][0]["kind"] == "transaction"
    t = ok(client.get(f"/api/graph/trace?dataset=elliptic&node={center}&direction=forward"))
    assert t["temporal_reach"] <= t["static_reach"]
    e = ok(client.get(f"/api/explanations/{center}?dataset=elliptic"))
    assert all(c["feature"].startswith("local_") for c in e["contributions"])
    assert "anonymised" in e["contributions"][0]["description"]
    for url in (f"/api/accounts?dataset=elliptic", f"/api/graph/chains?dataset=elliptic",
                "/api/analytics/patterns?dataset=elliptic"):
        r = client.get(url)
        assert r.status_code == 400, url
    r = client.post("/api/fraud/score?dataset=elliptic", json={"sender": "a", "receiver": "b", "amount": 1,
                                                                "timestamp": "2025-01-01T00:00:00Z"})
    assert r.status_code == 400


def test_reload_is_idempotent(env, db):
    from app.services import graph_service, loader, ml_service

    before = db.scalar(select(func.count()).select_from(Prediction))
    loader.load_synthetic(db, build_feature_store=False)
    assert db.scalar(select(func.count()).select_from(Transaction).where(Transaction.dataset_id == "synthetic")) \
        == len(env["dataset"].transactions)
    ml_service.register_models(db, "synthetic")
    ml_service.score_dataset(db, "synthetic", global_sample=30)
    graph_service.clear()
    assert db.scalar(select(func.count()).select_from(Prediction)) == before
    assert db.scalar(select(func.count()).select_from(Dataset)) >= 1
