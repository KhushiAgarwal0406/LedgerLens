"""Modules 4 and 5 - AI Fraud Detection Engine and Explainable AI."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.deps import DatasetDep, DbDep, ModelDep
from app.errors import ApiError
from app.models import ModelVersion, Prediction, Transaction
from app.routes.common import model_out
from app.schemas import ScoreRequest
from app.services import ml_service

router = APIRouter(prefix="/api", tags=["fraud", "explainability"])


@router.post("/fraud/score")
def score_transaction(body: ScoreRequest, db: DbDep, ds: DatasetDep):
    """Score a new (hypothetical) synthetic transaction with every registered model.

    Features are computed point-in-time from the sender's and receiver's
    stored history before `timestamp`, with the same code used in training.
    Nothing is written to the database."""
    if ds.kind != "synthetic":
        raise ApiError(400, "not_applicable", "Ad-hoc scoring needs account-level history (synthetic dataset). "
                                              "Elliptic features are pre-computed and anonymised.")
    models = list(db.scalars(select(ModelVersion).where(ModelVersion.dataset_id == ds.id)
                             .order_by(ModelVersion.algorithm)))
    if not models:
        raise ApiError(409, "no_model", "No trained model registered")
    ts = body.timestamp
    if ts.tzinfo is None:
        from datetime import timezone

        ts = ts.replace(tzinfo=timezone.utc)
    X = ml_service.features_for_new_transaction(db, ds.id, body.sender, body.receiver, body.amount, ts,
                                                body.tx_type)
    known = {a for (a,) in db.execute(select(Transaction.sender).where(
        Transaction.dataset_id == ds.id, Transaction.sender.in_([body.sender, body.receiver])).limit(2))}
    results = []
    for mv in models:
        p = float(ml_service.load_model(mv).predict_proba(X[ml_service.feature_names(mv)])[:, 1][0])
        results.append({"model_id": mv.id, "algorithm": mv.algorithm, "label": ml_service.ALGORITHM_LABELS[mv.algorithm],
                        "score": p, "threshold": mv.decision_threshold, "flagged": p >= mv.decision_threshold,
                        "is_active": mv.is_active})
    chosen = next((m for m in models if m.id == body.explain_model_id), None) or \
        next((m for m in models if m.is_active), models[0])
    chosen_score = next(r["score"] for r in results if r["model_id"] == chosen.id)
    return {
        "input": body.model_dump(),
        "scores": results,
        "explained_model_id": chosen.id,
        "explanation": ml_service.explain_frame(chosen, X, chosen_score),
        "warnings": [] if known else ["Neither account has outgoing history; behavioural features default to zero."],
    }


@router.get("/explanations/global")
def global_explanation(db: DbDep, ds: DatasetDep, mv: ModelDep):
    """Mean |SHAP| per feature on a sample of the held-out test period."""
    imp = mv.global_importance or []
    return {"model": model_out(mv), "sample": mv.metrics.get("global_shap_sample"), "features": imp,
            "builtin_importance": mv.metrics.get("feature_importance")}


@router.get("/explanations/{tx_id}")
def explanation(tx_id: str, db: DbDep, ds: DatasetDep, mv: ModelDep):
    t = db.scalar(select(Transaction).where(Transaction.dataset_id == ds.id, Transaction.tx_id == tx_id))
    if t is None:
        raise ApiError(404, "transaction_not_found", f"Transaction '{tx_id}' not found")
    try:
        exp = ml_service.explain(db, mv, t)
    except LookupError as e:
        raise ApiError(409, "not_scored", str(e)) from e
    pred = db.scalar(select(Prediction).where(Prediction.id == exp.prediction_id))
    return {
        "tx_id": tx_id, "model": model_out(mv), "score": pred.score, "flagged": pred.flagged, "split": pred.split,
        "in_sample": pred.split == "train", "label": t.label,
        "method": exp.method, "output_space": exp.output_space, "base_value": exp.base_value,
        "contributions": exp.contributions, "summary": exp.summary,
        "additivity_check": exp.base_value + sum(c["shap"] for c in exp.contributions),
    }


@router.get("/fraud/alerts")
def alerts(
    db: DbDep, ds: DatasetDep, mv: ModelDep,
    split: Annotated[str | None, Query(pattern="^(train|val|test)$")] = "test",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    """Alert queue: flagged transactions, highest risk first, with their review status."""
    from app.models import CaseNote
    from app.routes.common import tx_out, tx_select

    q = tx_select(ds.id, mv.id).where(Prediction.flagged.is_(True))
    if split:
        q = q.where(Prediction.split == split)
    rows = db.execute(q.order_by(Prediction.score.desc()).limit(limit)).all()
    ids = [r[0].tx_id for r in rows]
    status = {}
    for n in db.scalars(select(CaseNote).where(CaseNote.dataset_id == ds.id, CaseNote.subject_type == "transaction",
                                               CaseNote.subject_id.in_(ids)).order_by(CaseNote.created_at)):
        status[n.subject_id] = n.status
    return {"model": model_out(mv), "items": [{**tx_out(r).model_dump(), "case_status": status.get(r[0].tx_id)}
                                              for r in rows]}
