"""Load datasets into the database and build the per-dataset feature store.

The two datasets are loaded into separate `datasets` rows and never mixed:
every query in the API is filtered by `dataset_id`.

Feature store: model inputs are written to
``data/processed/<dataset>/features.parquet`` (index = tx_id). Keeping them
out of the relational tables keeps the Elliptic load (203k x 165 floats)
fast; the API reads the file once and keeps it in memory.
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import delete, insert
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Account, Dataset, Transaction, TxFlowEdge

log = logging.getLogger(__name__)
CHUNK = 5000

SYNTHETIC_ID = "synthetic"
ELLIPTIC_ID = "elliptic"


def feature_store_path(dataset_id: str) -> Path:
    return get_settings().processed_dir / dataset_id / "features.parquet"


def _bulk(db: Session, model, rows: list[dict]) -> None:
    for i in range(0, len(rows), CHUNK):
        db.execute(insert(model), rows[i:i + CHUNK])


def _reset(db: Session, dataset_id: str) -> None:
    # explicit order so it also works where ON DELETE CASCADE is not enforced
    from app.models import CaseNote, Explanation, ModelVersion, Prediction

    mv_ids = [m for (m,) in db.query(ModelVersion.id).filter(ModelVersion.dataset_id == dataset_id)]
    if mv_ids:
        pred_ids = db.query(Prediction.id).filter(Prediction.model_version_id.in_(mv_ids))
        db.execute(delete(Explanation).where(Explanation.prediction_id.in_(pred_ids)))
        db.execute(delete(Prediction).where(Prediction.model_version_id.in_(mv_ids)))
        db.execute(delete(ModelVersion).where(ModelVersion.id.in_(mv_ids)))
    for model in (CaseNote, TxFlowEdge, Transaction, Account):
        db.execute(delete(model).where(model.dataset_id == dataset_id))
    db.execute(delete(Dataset).where(Dataset.id == dataset_id))
    db.flush()


def _none(v):
    return None if v is None or (isinstance(v, float) and np.isnan(v)) else v


def load_synthetic(db: Session, data_dir: str | Path | None = None, build_feature_store: bool = True) -> Dataset:
    """Load the SYNTHETIC dataset written by scripts/generate_synthetic.py."""
    from app.data.synthetic_generator import load_saved
    from app.ml.features import build_features

    d = Path(data_dir or get_settings().data_dir / "synthetic")
    if not (d / "manifest.json").exists():
        raise FileNotFoundError(f"No synthetic dataset in {d}; run `python -m scripts.generate_synthetic`")
    tx, acc, patterns, manifest = load_saved(d)
    _reset(db, SYNTHETIC_ID)
    ds = Dataset(
        id=SYNTHETIC_ID, kind="synthetic", name="Synthetic AML (account graph)",
        disclaimer=manifest["disclaimer"], manifest={**manifest, "patterns": len(patterns)},
        node_count=len(acc), edge_count=len(tx),
    )
    db.add(ds)
    db.flush()
    _bulk(db, Account, [
        {"dataset_id": SYNTHETIC_ID, "account_id": r.account_id, "account_type": r.account_type,
         "opened_at": r.opened_at.to_pydatetime(), "is_mule": bool(r.is_mule)}
        for r in acc.itertuples(index=False)
    ])
    _bulk(db, Transaction, [
        {"dataset_id": SYNTHETIC_ID, "tx_id": r.tx_id, "sender": r.sender, "receiver": r.receiver,
         "amount": float(r.amount), "timestamp": r.timestamp.to_pydatetime(), "time_step": int(r.time_step),
         "tx_type": r.tx_type, "label": 1 if r.label == "illicit" else 0,
         "pattern_id": _none(r.pattern_id), "pattern_type": _none(r.pattern_type)}
        for r in tx.itertuples(index=False)
    ])
    db.commit()
    if build_feature_store:
        X = build_features(tx, acc)
        X.index = tx["tx_id"].astype(str).to_numpy()
        p = feature_store_path(SYNTHETIC_ID)
        p.parent.mkdir(parents=True, exist_ok=True)
        X.to_parquet(p)
    log.info("loaded synthetic dataset: %d accounts, %d transactions", len(acc), len(tx))
    return ds


def load_elliptic(db: Session, raw_dir: str | Path) -> Dataset:
    """Load the REAL Elliptic dataset (validated by app.ml.elliptic.load)."""
    from app.ml import elliptic

    data = elliptic.load(raw_dir)
    _reset(db, ELLIPTIC_ID)
    summary = data.summary()
    ds = Dataset(
        id=ELLIPTIC_ID, kind="elliptic", name="Elliptic Bitcoin (real, transaction graph)",
        disclaimer=None, manifest={"summary": summary, "source": "Weber et al., 2019", "raw_dir": str(raw_dir)},
        node_count=summary["nodes"], edge_count=summary["edges"],
    )
    db.add(ds)
    db.flush()
    n = data.nodes
    _bulk(db, Transaction, [
        {"dataset_id": ELLIPTIC_ID, "tx_id": str(t), "sender": None, "receiver": None, "amount": None,
         "timestamp": None, "time_step": int(s), "tx_type": None, "label": int(lab),
         "pattern_id": None, "pattern_type": None}
        for t, s, lab in zip(n["txId"], n["time_step"], n["label"])
    ])
    src, dst = data.edges.columns[:2]
    _bulk(db, TxFlowEdge, [
        {"dataset_id": ELLIPTIC_ID, "src_tx": str(a), "dst_tx": str(b)}
        for a, b in zip(data.edges[src], data.edges[dst])
    ])
    db.commit()
    X = n[elliptic.FEATURE_COLS].copy()
    X.index = n["txId"].astype(str).to_numpy()
    p = feature_store_path(ELLIPTIC_ID)
    p.parent.mkdir(parents=True, exist_ok=True)
    X.to_parquet(p)
    log.info("loaded elliptic dataset: %s", summary)
    return ds


def load_feature_store(dataset_id: str) -> pd.DataFrame:
    p = feature_store_path(dataset_id)
    if not p.exists():
        raise FileNotFoundError(f"Feature store missing for {dataset_id}: {p}")
    return pd.read_parquet(p)
