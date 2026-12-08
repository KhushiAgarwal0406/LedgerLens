"""Module 7b - Model Analytics. Every number comes from stored evaluation output
or is recomputed from stored predictions and ground-truth labels."""

from __future__ import annotations

from typing import Annotated, Literal

import numpy as np
from fastapi import APIRouter, Query
from sqlalchemy import select

from app.deps import DatasetDep, DbDep, ModelDep
from app.errors import ApiError
from app.models import ModelVersion, Prediction, Transaction
from app.routes.common import model_out

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/models")
def models_detail(db: DbDep, ds: DatasetDep):
    """Full evaluation output (curves, per-period metrics, importances) for every model."""
    out = []
    for m in db.scalars(select(ModelVersion).where(ModelVersion.dataset_id == ds.id)
                        .order_by(ModelVersion.version, ModelVersion.algorithm)):
        met = m.metrics
        out.append({
            **model_out(m).model_dump(),
            "split": met.get("split"), "split_sizes": met.get("split_sizes"),
            "threshold_selection": met.get("threshold_selection"),
            "test_curves": {"pr": met["test"].get("pr_curve"), "roc": met["test"].get("roc_curve")},
            "per_time_step": met["test"].get("per_time_step"),
            "feature_importance": met.get("feature_importance"),
            "global_shap": (m.global_importance or [])[:15],
            "disclaimer": met.get("disclaimer"),
        })
    return {"dataset": ds.id, "is_real": ds.kind == "elliptic", "disclaimer": ds.disclaimer, "models": out}


def _scores(db, mv: ModelVersion, split: str):
    rows = db.execute(select(Prediction.score, Transaction.label, Transaction.pattern_type)
                      .join(Transaction, Transaction.id == Prediction.transaction_id)
                      .where(Prediction.model_version_id == mv.id, Prediction.split == split,
                             Transaction.label >= 0)).all()
    return (np.array([r.score for r in rows]), np.array([r.label for r in rows]),
            np.array([r.pattern_type or "" for r in rows], dtype=object))


@router.get("/threshold")
def threshold(
    db: DbDep, ds: DatasetDep, mv: ModelDep,
    value: Annotated[float, Query(ge=0, le=1)],
    split: Literal["val", "test"] = "val",
):
    """Precision / recall / alert volume at an arbitrary threshold, recomputed from
    stored predictions. Threshold choices should be made on `val`, not `test`."""
    s, y, _ = _scores(db, mv, split)
    if len(y) == 0:
        raise ApiError(409, "no_predictions", "No labelled predictions on this split")
    pred = s >= value
    tp = int((pred & (y == 1)).sum())
    fp = int((pred & (y == 0)).sum())
    fn = int((~pred & (y == 1)).sum())
    tn = int((~pred & (y == 0)).sum())
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f1 = 2 * p * r / (p + r) if p and r else 0.0
    # sweep for the chart
    grid = np.linspace(0.01, 0.99, 50)
    sweep = []
    for t in grid:
        pr_ = s >= t
        tp_ = int((pr_ & (y == 1)).sum())
        fp_ = int((pr_ & (y == 0)).sum())
        fn_ = int((~pr_ & (y == 1)).sum())
        pp = tp_ / (tp_ + fp_) if tp_ + fp_ else None
        rr = tp_ / (tp_ + fn_) if tp_ + fn_ else None
        sweep.append({"threshold": round(float(t), 3), "precision": pp, "recall": rr, "alerts": tp_ + fp_})
    return {"model_id": mv.id, "split": split, "threshold": value, "chosen_threshold": mv.decision_threshold,
            "n": int(len(y)), "positives": int(y.sum()), "alerts": tp + fp,
            "precision": p, "recall": r, "f1": f1, "confusion_matrix": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
            "sweep": sweep}


@router.get("/patterns")
def pattern_recall(db: DbDep, ds: DatasetDep):
    """Test-period recall per planted pattern type for every model (synthetic only)."""
    if ds.kind != "synthetic":
        raise ApiError(400, "not_applicable", "Pattern ground truth exists only in the synthetic dataset")
    res = []
    for mv in db.scalars(select(ModelVersion).where(ModelVersion.dataset_id == ds.id).order_by(ModelVersion.algorithm)):
        s, y, pt = _scores(db, mv, "test")
        row = {"model_id": mv.id, "algorithm": mv.algorithm, "by_pattern": {}}
        for p in sorted(set(pt) - {""}):
            m = pt == p
            row["by_pattern"][p] = {"n": int(m.sum()), "detected": int((s[m] >= mv.decision_threshold).sum()),
                                    "recall": float((s[m] >= mv.decision_threshold).mean())}
        res.append(row)
    return {"split": "test", "models": res}


@router.get("/agreement")
def agreement(db: DbDep, ds: DatasetDep, top_k: Annotated[int, Query(ge=10, le=2000)] = 200):
    """How much the models agree on the test period: Spearman rank correlation and
    overlap of their top-k highest-risk transactions."""
    models = list(db.scalars(select(ModelVersion).where(ModelVersion.dataset_id == ds.id)
                             .order_by(ModelVersion.version, ModelVersion.algorithm)))
    vecs = {}
    for mv in models:
        rows = db.execute(select(Prediction.transaction_id, Prediction.score).where(
            Prediction.model_version_id == mv.id, Prediction.split == "test").order_by(Prediction.transaction_id)).all()
        vecs[mv.id] = (np.array([r[0] for r in rows]), np.array([r[1] for r in rows]))
    pairs = []
    for i, a in enumerate(models):
        for b in models[i + 1:]:
            ia, sa = vecs[a.id]
            ib, sb = vecs[b.id]
            if len(sa) == 0 or len(sa) != len(sb) or not np.array_equal(ia, ib):
                continue
            ra, rb = sa.argsort().argsort(), sb.argsort().argsort()
            rho = float(np.corrcoef(ra, rb)[0, 1])
            k = min(top_k, len(sa))
            ta, tb = set(ia[np.argsort(-sa)[:k]]), set(ib[np.argsort(-sb)[:k]])
            pairs.append({"a": a.id, "b": b.id, "a_label": a.algorithm, "b_label": b.algorithm,
                          "spearman": rho, "top_k": k, "top_k_overlap": len(ta & tb) / k})
    return {"split": "test", "pairs": pairs}
