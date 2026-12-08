"""Query helpers shared by routes."""

from __future__ import annotations

from sqlalchemy import Select, and_, select

from app.models import ModelVersion, Prediction, Transaction
from app.schemas import ModelOut, TransactionOut
from app.services.ml_service import ALGORITHM_LABELS


def tx_select(dataset_id: str, model_id: int | None) -> Select:
    """Transactions of a dataset joined (left) with one model's predictions."""
    cond = and_(Prediction.transaction_id == Transaction.id, Prediction.model_version_id == (model_id or -1))
    return (select(Transaction, Prediction.score, Prediction.flagged, Prediction.split)
            .outerjoin(Prediction, cond).where(Transaction.dataset_id == dataset_id))


def tx_out(row) -> TransactionOut:
    t: Transaction = row[0]
    return TransactionOut(
        tx_id=t.tx_id, sender=t.sender, receiver=t.receiver, amount=t.amount, timestamp=t.timestamp,
        time_step=t.time_step, tx_type=t.tx_type, label=t.label, pattern_id=t.pattern_id,
        pattern_type=t.pattern_type, score=row[1], flagged=row[2], split=row[3],
    )


def model_out(m: ModelVersion) -> ModelOut:
    met = m.metrics or {}

    def strip(rep: dict) -> dict:
        return {k: v for k, v in (rep or {}).items() if k not in {"pr_curve", "roc_curve", "per_time_step"}}

    return ModelOut(
        id=m.id, dataset_id=m.dataset_id, algorithm=m.algorithm,
        label=ALGORITHM_LABELS.get(m.algorithm, m.algorithm), version=m.version, is_active=m.is_active,
        decision_threshold=m.decision_threshold, trained_at=m.trained_at,
        feature_count=len(met.get("feature_names", [])), validation=strip(met.get("validation")),
        test=strip(met.get("test")), class_weighting=met.get("class_weighting"),
        fit_seconds=met.get("fit_seconds"),
    )
