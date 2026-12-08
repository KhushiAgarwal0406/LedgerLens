"""Integration fixtures: a small synthetic dataset, real trained models, a real
database (SQLite by default, PostgreSQL when LEDGERLENS_TEST_DATABASE_URL is set),
and a FastAPI TestClient.

Built once per test session (~30 s): generate -> train LR/RF/XGBoost ->
migrate -> load -> register -> score.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

TEST_DB_ENV = "LEDGERLENS_TEST_DATABASE_URL"


@pytest.fixture(scope="session")
def env(tmp_path_factory):
    root = tmp_path_factory.mktemp("ll")
    data_dir, art_dir = root / "data", root / "artifacts"
    os.environ["LEDGERLENS_DATA_DIR"] = str(data_dir)
    os.environ["LEDGERLENS_ARTIFACTS_DIR"] = str(art_dir)
    os.environ["LEDGERLENS_SHAP_GLOBAL_SAMPLE"] = "60"
    url = os.environ.get(TEST_DB_ENV) or f"sqlite:///{root / 'test.db'}"
    os.environ["LEDGERLENS_DATABASE_URL"] = url
    from app.config import get_settings

    get_settings.cache_clear()
    from app import database

    database.configure(url)
    from app.database import Base
    import app.models  # noqa: F401

    Base.metadata.drop_all(database.engine())
    Base.metadata.create_all(database.engine())

    from app.data.synthetic_generator import DISCLAIMER, SyntheticConfig, generate
    from app.ml.features import build_features
    from app.ml.train import Split, train_and_evaluate

    cfg = SyntheticConfig(seed=11, n_accounts=400, days=45, n_fan_in=8, n_fan_out=6, n_cycles=8,
                          n_layering=8, n_pass_through=6, n_mule_accounts=50)
    ds = generate(cfg)
    ds.save(data_dir / "synthetic")
    X = build_features(ds.transactions, ds.accounts)
    y = (ds.transactions["label"] == "illicit").astype(int).to_numpy()
    train_and_evaluate(X, y, ds.transactions["time_step"].to_numpy(), Split((1, 30), (31, 37), (38, 45)),
                       "synthetic", "synthetic", out_dir=art_dir, extra_meta={"disclaimer": DISCLAIMER})

    from app.services import graph_service, loader, ml_service

    ml_service.clear_caches()
    graph_service.clear()
    with database.session_factory()() as db:
        loader.load_synthetic(db)
        ml_service.register_models(db, "synthetic")
        ml_service.score_dataset(db, "synthetic")
    yield {"root": root, "data_dir": data_dir, "artifacts": art_dir, "url": url, "dataset": ds}
    ml_service.clear_caches()
    graph_service.clear()


@pytest.fixture(scope="session")
def client(env):
    from fastapi.testclient import TestClient

    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c


@pytest.fixture()
def db(env):
    from app import database

    s = database.session_factory()()
    yield s
    s.close()


@pytest.fixture(scope="session")
def patterns(env) -> list[dict]:
    import json

    return json.loads((Path(env["data_dir"]) / "synthetic" / "patterns.json").read_text())


def ok(resp, status: int = 200):
    assert resp.status_code == status, resp.text
    return resp.json()
