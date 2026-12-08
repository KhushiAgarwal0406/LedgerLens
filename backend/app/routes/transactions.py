"""Module 2 - Transaction Monitoring."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Query
from sqlalchemy import func, or_, select

from app.deps import DatasetDep, DbDep, OptModelDep
from app.errors import ApiError
from app.models import ModelVersion, Prediction, Transaction
from app.routes.common import tx_out, tx_select
from app.schemas import TransactionPage
from app.services import ml_service

router = APIRouter(prefix="/api/transactions", tags=["transactions"])

SORTS = {"timestamp", "amount", "score", "time_step", "tx_id"}


@router.get("", response_model=TransactionPage)
def list_transactions(
    db: DbDep, ds: DatasetDep, mv: OptModelDep,
    q: Annotated[str | None, Query(max_length=40, description="tx id or account id (substring)")] = None,
    account: Annotated[str | None, Query(max_length=40, description="exact account (sender or receiver)")] = None,
    min_score: Annotated[float | None, Query(ge=0, le=1)] = None,
    max_score: Annotated[float | None, Query(ge=0, le=1)] = None,
    flagged: bool | None = None,
    label: Annotated[int | None, Query(ge=-1, le=1)] = None,
    tx_type: Annotated[str | None, Query(max_length=30)] = None,
    pattern_type: Annotated[str | None, Query(max_length=30)] = None,
    split: Literal["train", "val", "test"] | None = None,
    step_from: Annotated[int | None, Query(ge=0)] = None,
    step_to: Annotated[int | None, Query(ge=0)] = None,
    amount_min: Annotated[float | None, Query(ge=0)] = None,
    amount_max: Annotated[float | None, Query(ge=0)] = None,
    sort: str = "timestamp",
    order: Literal["asc", "desc"] = "desc",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
):
    if sort not in SORTS:
        raise ApiError(422, "validation_error", f"sort must be one of {sorted(SORTS)}")
    if step_from is not None and step_to is not None and step_from > step_to:
        raise ApiError(422, "validation_error", "step_from must be <= step_to")
    stmt = tx_select(ds.id, mv.id if mv else None)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Transaction.tx_id.ilike(like), Transaction.sender.ilike(like),
                              Transaction.receiver.ilike(like)))
    if account:
        stmt = stmt.where(or_(Transaction.sender == account, Transaction.receiver == account))
    if min_score is not None:
        stmt = stmt.where(Prediction.score >= min_score)
    if max_score is not None:
        stmt = stmt.where(Prediction.score <= max_score)
    if flagged is not None:
        stmt = stmt.where(Prediction.flagged.is_(flagged))
    if label is not None:
        stmt = stmt.where(Transaction.label == label)
    if tx_type:
        stmt = stmt.where(Transaction.tx_type == tx_type)
    if pattern_type:
        stmt = stmt.where(Transaction.pattern_type == pattern_type)
    if split:
        stmt = stmt.where(Prediction.split == split)
    if step_from is not None:
        stmt = stmt.where(Transaction.time_step >= step_from)
    if step_to is not None:
        stmt = stmt.where(Transaction.time_step <= step_to)
    if amount_min is not None:
        stmt = stmt.where(Transaction.amount >= amount_min)
    if amount_max is not None:
        stmt = stmt.where(Transaction.amount <= amount_max)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    col = Prediction.score if sort == "score" else getattr(Transaction, sort)
    if sort == "timestamp" and ds.kind != "synthetic":
        col = Transaction.time_step
    primary = col.desc().nulls_last() if order == "desc" else col.asc().nulls_last()
    stmt = stmt.order_by(primary, Transaction.id.desc() if order == "desc" else Transaction.id)
    rows = db.execute(stmt.offset((page - 1) * page_size).limit(page_size)).all()
    return TransactionPage(items=[tx_out(r) for r in rows], total=total or 0, page=page, page_size=page_size,
                           model_id=mv.id if mv else None)


@router.get("/facets")
def facets(db: DbDep, ds: DatasetDep):
    """Values available for the filter controls."""
    types = [t for (t,) in db.execute(select(Transaction.tx_type).where(Transaction.dataset_id == ds.id)
                                      .group_by(Transaction.tx_type)) if t]
    patterns = [p for (p,) in db.execute(select(Transaction.pattern_type).where(Transaction.dataset_id == ds.id)
                                         .group_by(Transaction.pattern_type)) if p]
    lo, hi = db.execute(select(func.min(Transaction.time_step), func.max(Transaction.time_step))
                        .where(Transaction.dataset_id == ds.id)).one()
    return {"tx_types": sorted(types), "pattern_types": sorted(patterns), "time_steps": [lo, hi]}


@router.get("/{tx_id}")
def transaction_detail(tx_id: str, db: DbDep, ds: DatasetDep, mv: OptModelDep):
    t = db.scalar(select(Transaction).where(Transaction.dataset_id == ds.id, Transaction.tx_id == tx_id))
    if t is None:
        raise ApiError(404, "transaction_not_found", f"Transaction '{tx_id}' not found in '{ds.id}'")
    scores = []
    for m, p in db.execute(select(ModelVersion, Prediction).join(Prediction, Prediction.model_version_id == ModelVersion.id)
                           .where(Prediction.transaction_id == t.id).order_by(ModelVersion.algorithm)):
        scores.append({"model_id": m.id, "algorithm": m.algorithm, "label": ml_service.ALGORITHM_LABELS.get(m.algorithm),
                       "version": m.version, "score": p.score, "flagged": p.flagged, "split": p.split,
                       "threshold": m.decision_threshold, "is_active": m.is_active})
    feats = []
    try:
        X = ml_service.features(ds.id)
        if tx_id in X.index:
            cols = ml_service.feature_names(mv) if mv else list(X.columns)
            row = X.loc[tx_id, cols]
            feats = [{"feature": c, "description": ml_service.describe(c), "value": float(row[c]),
                      "display_value": ml_service.display_value(c, float(row[c]))} for c in cols]
    except FileNotFoundError:
        pass
    active = next((s for s in scores if mv and s["model_id"] == mv.id), None)
    return {
        "transaction": tx_out((t, active and active["score"], active and active["flagged"],
                               active and active["split"])),
        "scores": scores,
        "features": feats,
        "in_sample": bool(active and active["split"] == "train"),
    }
