"""Model registry, batch scoring and SHAP explanations.

* `register_models` reads artifacts written by app/ml/train.py (model.joblib +
  metrics.json), creates `model_versions` rows and makes the model with the
  best *validation* PR-AUC active. The test split is never used for choosing.
* `score_dataset` scores every transaction with every registered model and
  stores the result in `predictions`. Each prediction records its split;
  scores on the training period are in-sample and are labelled as such.
* `explain` computes exact SHAP values (TreeExplainer for tree models,
  LinearExplainer for logistic regression) and builds the plain-language
  summary only from those values and FEATURE_DESCRIPTIONS.
"""

from __future__ import annotations

import json
import logging
import math
import threading
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Dataset, Explanation, ModelVersion, Prediction, Transaction
from app.services.loader import load_feature_store

log = logging.getLogger(__name__)

ALGORITHM_LABELS = {
    "logistic_regression": "Logistic Regression",
    "random_forest": "Random Forest",
    "xgboost": "XGBoost",
}

# artifact folder -> dataset id
ARTIFACT_GROUPS = {"synthetic": "synthetic", "elliptic_all": "elliptic", "elliptic_local": "elliptic"}


# --------------------------------------------------------------------------- registry
def register_models(db: Session, dataset_id: str, artifacts_dir: str | Path | None = None) -> list[ModelVersion]:
    root = Path(artifacts_dir or get_settings().artifacts_dir)
    existing = {(m.algorithm, m.version): m for m in
                db.scalars(select(ModelVersion).where(ModelVersion.dataset_id == dataset_id))}
    created: list[ModelVersion] = []
    for group, ds in ARTIFACT_GROUPS.items():
        if ds != dataset_id or not (root / group).is_dir():
            continue
        for algo_dir in sorted(p for p in (root / group).iterdir() if p.is_dir()):
            mfile, model_file = algo_dir / "metrics.json", algo_dir / "model.joblib"
            if not (mfile.exists() and model_file.exists()):
                continue
            metrics = json.loads(mfile.read_text())
            key = (metrics["algorithm"], group)
            mv = existing.get(key) or ModelVersion(dataset_id=dataset_id, algorithm=key[0], version=group)
            mv.artifact_path = str(model_file)
            mv.decision_threshold = float(metrics["decision_threshold"])
            mv.metrics = metrics
            mv.trained_at = datetime.fromisoformat(metrics["trained_at"]) if metrics.get("trained_at") else None
            db.add(mv)
            created.append(mv)
    db.flush()
    models = list(db.scalars(select(ModelVersion).where(ModelVersion.dataset_id == dataset_id)))
    if models:
        best = max(models, key=lambda m: m.metrics.get("validation", {}).get("pr_auc") or -1)
        for m in models:
            m.is_active = m.id == best.id
    db.commit()
    return created


def active_model(db: Session, dataset_id: str) -> ModelVersion | None:
    return db.scalar(select(ModelVersion).where(ModelVersion.dataset_id == dataset_id,
                                                ModelVersion.is_active.is_(True)))


def resolve_model(db: Session, dataset_id: str, model_id: int | None) -> ModelVersion | None:
    if model_id is None:
        return active_model(db, dataset_id)
    mv = db.get(ModelVersion, model_id)
    if mv is None or mv.dataset_id != dataset_id:
        return None
    return mv


# --------------------------------------------------------------------------- artifacts cache
_lock = threading.Lock()
_models: dict[str, Any] = {}
_features: dict[str, pd.DataFrame] = {}


def load_model(mv: ModelVersion):
    with _lock:
        if mv.artifact_path not in _models:
            _models[mv.artifact_path] = joblib.load(mv.artifact_path)
        return _models[mv.artifact_path]


def features(dataset_id: str) -> pd.DataFrame:
    with _lock:
        if dataset_id not in _features:
            _features[dataset_id] = load_feature_store(dataset_id)
        return _features[dataset_id]


def clear_caches() -> None:
    with _lock:
        _models.clear()
        _features.clear()
        _explainers.clear()


def feature_names(mv: ModelVersion) -> list[str]:
    return list(mv.metrics["feature_names"])


def split_of(mv: ModelVersion, step: int) -> str:
    sp = mv.metrics["split"]
    for name in ("train", "val", "test"):
        lo, hi = sp[name]
        if lo <= step <= hi:
            return name
    return "outside"


# --------------------------------------------------------------------------- batch scoring
def score_dataset(db: Session, dataset_id: str, global_sample: int | None = None) -> dict[str, int]:
    """Score all transactions with every model of the dataset. Idempotent."""
    X_all = features(dataset_id)
    txs = db.execute(select(Transaction.id, Transaction.tx_id, Transaction.time_step)
                     .where(Transaction.dataset_id == dataset_id)).all()
    ids = np.array([t.id for t in txs])
    tx_ids = [t.tx_id for t in txs]
    steps = np.array([t.time_step for t in txs])
    X = X_all.reindex(tx_ids)
    if X.isna().any().any():
        raise ValueError("Feature store is out of sync with the transactions table; reload the dataset")
    out = {}
    rng = np.random.default_rng(0)
    for mv in db.scalars(select(ModelVersion).where(ModelVersion.dataset_id == dataset_id)):
        model = load_model(mv)
        cols = feature_names(mv)
        proba = model.predict_proba(X[cols])[:, 1]
        db.execute(delete(Explanation).where(Explanation.prediction_id.in_(
            select(Prediction.id).where(Prediction.model_version_id == mv.id))))
        db.execute(delete(Prediction).where(Prediction.model_version_id == mv.id))
        rows = [{"model_version_id": mv.id, "transaction_id": int(i), "score": float(p),
                 "flagged": bool(p >= mv.decision_threshold), "split": split_of(mv, int(s))}
                for i, p, s in zip(ids, proba, steps)]
        for k in range(0, len(rows), 5000):
            db.execute(insert(Prediction), rows[k:k + 5000])
        # global SHAP importance on a sample of the test period (mean |SHAP|)
        test_idx = np.flatnonzero([split_of(mv, int(s)) == "test" for s in steps])
        n = min(global_sample or get_settings().shap_global_sample, len(test_idx))
        if n:
            sample = rng.choice(test_idx, size=n, replace=False)
            sv, _, _ = shap_values(mv, X.iloc[sample][cols])
            imp = np.abs(sv).mean(axis=0)
            mean_signed = sv.mean(axis=0)
            mv.global_importance = sorted(
                ({"feature": f, "mean_abs_shap": float(a), "mean_shap": float(m),
                  "description": describe(f)} for f, a, m in zip(cols, imp, mean_signed)),
                key=lambda d: -d["mean_abs_shap"])
            mv.metrics = {**mv.metrics, "global_shap_sample": {"n": int(n), "split": "test"}}
        out[f"{mv.algorithm}/{mv.version}"] = len(rows)
        db.commit()
        log.info("scored %d transactions with %s/%s", len(rows), mv.algorithm, mv.version)
    return out


# --------------------------------------------------------------------------- SHAP
_explainers: dict[str, Any] = {}


@dataclass
class ShapInfo:
    method: str
    output_space: str


def _explainer(mv: ModelVersion):
    import shap

    key = mv.artifact_path
    if key in _explainers:
        return _explainers[key]
    model = load_model(mv)
    if mv.algorithm == "logistic_regression":
        scaler, lr = model[0], model[-1]
        X = features(mv.dataset_id)[feature_names(mv)]
        steps = _feature_steps(mv)
        lo, hi = mv.metrics["split"]["train"]
        bg = X[(steps >= lo) & (steps <= hi)] if steps is not None else X
        bg = bg.sample(n=min(1000, len(bg)), random_state=0)
        exp = shap.LinearExplainer(lr, shap.maskers.Independent(scaler.transform(bg), max_samples=1000))
        val = (exp, ShapInfo("LinearExplainer", "log_odds"), scaler)
    else:
        exp = shap.TreeExplainer(model)
        space = "log_odds" if mv.algorithm == "xgboost" else "probability"
        val = (exp, ShapInfo("TreeExplainer", space), None)
    _explainers[key] = val
    return val


_steps_cache: dict[str, pd.Series] = {}


def _feature_steps(mv: ModelVersion) -> np.ndarray | None:
    """time_step aligned with the feature store (for the training background)."""
    from app.database import session_factory

    ds = mv.dataset_id
    if ds not in _steps_cache:
        with session_factory()() as db:
            rows = db.execute(select(Transaction.tx_id, Transaction.time_step)
                              .where(Transaction.dataset_id == ds)).all()
        _steps_cache[ds] = pd.Series({r.tx_id: r.time_step for r in rows})
    return _steps_cache[ds].reindex(features(ds).index).to_numpy()


def shap_values(mv: ModelVersion, X: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, ShapInfo]:
    """SHAP values (n x features) and base values (n,) for the positive class."""
    exp, info, scaler = _explainer(mv)
    Xin = scaler.transform(X) if scaler is not None else X
    sv = exp(Xin)
    vals = sv.values if sv.values.ndim == 2 else sv.values[:, :, 1]
    base = np.asarray(sv.base_values)
    base = base if base.ndim == 1 else base[:, 1]
    return np.asarray(vals, dtype=float), np.broadcast_to(base, (len(vals),)).astype(float), info


# --------------------------------------------------------------------------- language
def describe(feature: str) -> str:
    from app.ml.features import FEATURE_DESCRIPTIONS

    if feature in FEATURE_DESCRIPTIONS:
        # values are shown un-logged by display_value, so drop the "(log)" hint
        return FEATURE_DESCRIPTIONS[feature].replace(" (log scale)", "").replace(" (log)", "")
    if feature.startswith("local_"):
        return f"anonymised local feature #{int(feature[6:])} (Elliptic)"
    if feature.startswith("agg_"):
        return f"anonymised aggregated neighbourhood feature #{int(feature[4:])} (Elliptic)"
    return feature


def display_value(feature: str, value: float) -> str:
    """Human-readable feature value (undo log scales, booleans as yes/no)."""
    if feature in {"near_threshold", "is_night", "is_weekend", "reverse_pair_recent"} or feature.startswith("type_"):
        return "yes" if value >= 0.5 else "no"
    if feature == "log_amount" or feature.endswith("_log"):
        raw = math.expm1(value)
        return f"{raw:,.0f}"
    if feature in {"hour_of_day"}:
        return f"{int(value):02d}:00"
    if feature.endswith("_days"):
        return f"{value:,.0f} days"
    if feature.startswith("hours_since"):
        return "none in last 7 days" if value >= 168 else f"{value:,.1f} h"
    if feature in {"passthrough_ratio", "amount_vs_sender_avg"}:
        return f"{value:.2f}x"
    if float(value).is_integer():
        return f"{int(value)}"
    return f"{value:.3g}"


def build_contributions(cols: list[str], x: np.ndarray, sv: np.ndarray) -> list[dict]:
    items = [{"feature": f, "description": describe(f), "value": float(v), "display_value": display_value(f, v),
              "shap": float(s)} for f, v, s in zip(cols, x, sv)]
    items.sort(key=lambda d: -abs(d["shap"]))
    return items


def summarize(contribs: list[dict], score: float, threshold: float, info: ShapInfo) -> str:
    """Plain-language explanation built only from SHAP values and descriptions."""
    up = [c for c in contribs if c["shap"] > 0][:3]
    down = [c for c in contribs if c["shap"] < 0][:2]
    verdict = ("is above the model's alert threshold" if score >= threshold
               else "is below the model's alert threshold")
    parts = [f"Risk score {score:.1%} {verdict} ({threshold:.1%})."]
    if up:
        parts.append("Raised mainly by: " + "; ".join(
            f"{c['description']} ({c['display_value']})" for c in up) + ".")
    if down:
        parts.append("Lowered by: " + "; ".join(
            f"{c['description']} ({c['display_value']})" for c in down) + ".")
    unit = "log-odds" if info.output_space == "log_odds" else "probability points"
    parts.append(f"Contributions are SHAP values in {unit}. A score is a risk indicator for review, "
                 "not a finding that fraud occurred.")
    return " ".join(parts)


def explain(db: Session, mv: ModelVersion, tx: Transaction) -> Explanation:
    """Cached SHAP explanation for (model, transaction)."""
    pred = db.scalar(select(Prediction).where(Prediction.model_version_id == mv.id,
                                              Prediction.transaction_id == tx.id))
    if pred is None:
        raise LookupError("Transaction has not been scored by this model")
    cached = db.scalar(select(Explanation).where(Explanation.prediction_id == pred.id))
    if cached is not None:
        return cached
    cols = feature_names(mv)
    x = features(mv.dataset_id).loc[[tx.tx_id], cols]
    sv, base, info = shap_values(mv, x)
    contribs = build_contributions(cols, x.to_numpy()[0], sv[0])
    exp = Explanation(prediction_id=pred.id, method=info.method, output_space=info.output_space,
                      base_value=float(base[0]), contributions=contribs,
                      summary=summarize(contribs, pred.score, mv.decision_threshold, info))
    db.add(exp)
    db.commit()
    return exp


def explain_frame(mv: ModelVersion, x: pd.DataFrame, score: float) -> dict:
    """Explanation for an ad-hoc feature row (not stored)."""
    cols = feature_names(mv)
    sv, base, info = shap_values(mv, x[cols])
    contribs = build_contributions(cols, x[cols].to_numpy()[0], sv[0])
    return {"method": info.method, "output_space": info.output_space, "base_value": float(base[0]),
            "contributions": contribs, "summary": summarize(contribs, score, mv.decision_threshold, info)}


# --------------------------------------------------------------------------- new transactions
def features_for_new_transaction(db: Session, dataset_id: str, sender: str, receiver: str, amount: float,
                                 timestamp: datetime, tx_type: str) -> pd.DataFrame:
    """Point-in-time features for a hypothetical synthetic transaction.

    Every feature depends only on earlier transactions that involve the sender
    or the receiver, so only those are loaded. The same `build_features` code
    used for training is applied, guaranteeing train/serve consistency.
    """
    from sqlalchemy import or_

    from app.ml.features import build_features
    from app.models import Account

    hist = db.execute(
        select(Transaction.tx_id, Transaction.sender, Transaction.receiver, Transaction.amount,
               Transaction.timestamp, Transaction.tx_type)
        .where(Transaction.dataset_id == dataset_id, Transaction.timestamp < timestamp,
               or_(Transaction.sender.in_([sender, receiver]), Transaction.receiver.in_([sender, receiver])))
    ).all()
    rows = [dict(r._mapping) for r in hist]
    rows.append({"tx_id": "__NEW__", "sender": sender, "receiver": receiver, "amount": float(amount),
                 "timestamp": timestamp, "tx_type": tx_type})
    tx = pd.DataFrame(rows)
    tx["timestamp"] = pd.to_datetime(tx["timestamp"], utc=True)
    acc_rows = db.execute(select(Account.account_id, Account.opened_at).where(
        Account.dataset_id == dataset_id, Account.account_id.in_([sender, receiver]))).all()
    acc = pd.DataFrame([dict(r._mapping) for r in acc_rows], columns=["account_id", "opened_at"])
    acc["opened_at"] = pd.to_datetime(acc["opened_at"], utc=True)
    X = build_features(tx, acc)
    return X.loc[[tx.index[-1]]]


def dataset_or_none(db: Session, dataset_id: str) -> Dataset | None:
    return db.get(Dataset, dataset_id)
