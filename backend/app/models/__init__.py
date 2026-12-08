"""ORM models.

Tables
  datasets        one row per loaded dataset (synthetic / elliptic); kept strictly apart
  accounts        account nodes of the synthetic account graph
  transactions    synthetic: account->account payments; elliptic: transaction nodes
  tx_flow_edges   elliptic: directed flows between transactions
  model_versions  trained model artifacts + their held-out metrics
  predictions     batch risk scores (one per model x transaction)
  explanations    cached SHAP explanations of a prediction
  case_notes      analyst notes / case status on accounts or transactions

`label` (ground truth: 1 illicit, 0 licit, -1 unknown) and model output
(`predictions.score`, `predictions.flagged`) are always separate columns.
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

JSONType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Dataset(Base):
    __tablename__ = "datasets"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)  # "synthetic", "elliptic"
    kind: Mapped[str] = mapped_column(String(20))  # synthetic | elliptic
    name: Mapped[str] = mapped_column(String(100))
    disclaimer: Mapped[str | None] = mapped_column(Text)
    manifest: Mapped[dict] = mapped_column(JSONType, default=dict)
    node_count: Mapped[int] = mapped_column(Integer, default=0)
    edge_count: Mapped[int] = mapped_column(Integer, default=0)
    loaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (UniqueConstraint("dataset_id", "account_id", name="uq_account"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[str] = mapped_column(String(40))
    account_type: Mapped[str | None] = mapped_column(String(30))
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # generator ground truth, used only for evaluation displays, never as a model feature
    is_mule: Mapped[bool] = mapped_column(Boolean, default=False)


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (
        UniqueConstraint("dataset_id", "tx_id", name="uq_tx"),
        Index("ix_tx_ds_step", "dataset_id", "time_step"),
        Index("ix_tx_ds_sender", "dataset_id", "sender"),
        Index("ix_tx_ds_receiver", "dataset_id", "receiver"),
        Index("ix_tx_ds_ts", "dataset_id", "timestamp"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"))
    tx_id: Mapped[str] = mapped_column(String(40))
    sender: Mapped[str | None] = mapped_column(String(40))
    receiver: Mapped[str | None] = mapped_column(String(40))
    amount: Mapped[float | None] = mapped_column(Float)
    timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    time_step: Mapped[int] = mapped_column(Integer)
    tx_type: Mapped[str | None] = mapped_column(String(30))
    label: Mapped[int] = mapped_column(Integer)  # 1 illicit, 0 licit, -1 unknown
    pattern_id: Mapped[str | None] = mapped_column(String(40), index=True)
    pattern_type: Mapped[str | None] = mapped_column(String(30))


class TxFlowEdge(Base):
    __tablename__ = "tx_flow_edges"
    __table_args__ = (Index("ix_flow_src", "dataset_id", "src_tx"), Index("ix_flow_dst", "dataset_id", "dst_tx"))

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"))
    src_tx: Mapped[str] = mapped_column(String(40))
    dst_tx: Mapped[str] = mapped_column(String(40))


class ModelVersion(Base):
    __tablename__ = "model_versions"
    __table_args__ = (UniqueConstraint("dataset_id", "algorithm", "version", name="uq_model_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"), index=True)
    algorithm: Mapped[str] = mapped_column(String(40))
    version: Mapped[str] = mapped_column(String(40))
    artifact_path: Mapped[str] = mapped_column(Text)
    decision_threshold: Mapped[float] = mapped_column(Float)
    metrics: Mapped[dict] = mapped_column(JSONType, default=dict)
    global_importance: Mapped[list | None] = mapped_column(JSONType)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    trained_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Prediction(Base):
    __tablename__ = "predictions"
    __table_args__ = (
        UniqueConstraint("model_version_id", "transaction_id", name="uq_prediction"),
        Index("ix_pred_model_score", "model_version_id", "score"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_version_id: Mapped[int] = mapped_column(ForeignKey("model_versions.id", ondelete="CASCADE"))
    transaction_id: Mapped[int] = mapped_column(ForeignKey("transactions.id", ondelete="CASCADE"), index=True)
    score: Mapped[float] = mapped_column(Float)
    flagged: Mapped[bool] = mapped_column(Boolean)
    split: Mapped[str] = mapped_column(String(10))  # train | val | test (train scores are in-sample)

    transaction: Mapped[Transaction] = relationship(lazy="joined")


class Explanation(Base):
    __tablename__ = "explanations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    prediction_id: Mapped[int] = mapped_column(
        ForeignKey("predictions.id", ondelete="CASCADE"), unique=True
    )
    method: Mapped[str] = mapped_column(String(40))  # TreeExplainer | LinearExplainer
    output_space: Mapped[str] = mapped_column(String(20))  # log_odds | probability
    base_value: Mapped[float] = mapped_column(Float)
    contributions: Mapped[list] = mapped_column(JSONType)
    summary: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CaseNote(Base):
    __tablename__ = "case_notes"
    __table_args__ = (Index("ix_case_subject", "dataset_id", "subject_type", "subject_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id", ondelete="CASCADE"))
    subject_type: Mapped[str] = mapped_column(String(20))  # account | transaction
    subject_id: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="open")  # open | escalated | closed
    author: Mapped[str] = mapped_column(String(60), default="analyst")
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
