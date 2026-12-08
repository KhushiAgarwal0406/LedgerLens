"""Pydantic request / response schemas."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Orm(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ----------------------------------------------------------------- datasets / models
class DatasetOut(Orm):
    id: str
    kind: str
    name: str
    disclaimer: str | None
    node_count: int
    edge_count: int
    loaded_at: datetime
    is_real: bool
    graph_kind: str


class ModelOut(BaseModel):
    id: int
    dataset_id: str
    algorithm: str
    label: str
    version: str
    is_active: bool
    decision_threshold: float
    trained_at: datetime | None
    feature_count: int
    validation: dict
    test: dict
    class_weighting: str | None = None
    fit_seconds: float | None = None


# ----------------------------------------------------------------- transactions
class TransactionOut(BaseModel):
    tx_id: str
    sender: str | None
    receiver: str | None
    amount: float | None
    timestamp: datetime | None
    time_step: int
    tx_type: str | None
    label: int = Field(description="ground truth: 1 illicit, 0 licit, -1 unknown")
    pattern_id: str | None
    pattern_type: str | None
    score: float | None = Field(None, description="model risk score (0-1); not a determination")
    flagged: bool | None = None
    split: str | None = None


class TransactionPage(BaseModel):
    items: list[TransactionOut]
    total: int
    page: int
    page_size: int
    model_id: int | None


# ----------------------------------------------------------------- scoring
TxType = Literal["transfer", "merchant_payment", "salary", "payment"]


class ScoreRequest(BaseModel):
    sender: str = Field(min_length=1, max_length=40)
    receiver: str = Field(min_length=1, max_length=40)
    amount: float = Field(gt=0, le=1e9)
    timestamp: datetime
    tx_type: TxType = "transfer"
    explain_model_id: int | None = None

    @field_validator("receiver")
    @classmethod
    def _different(cls, v: str, info):
        if v == info.data.get("sender"):
            raise ValueError("sender and receiver must differ")
        return v


# ----------------------------------------------------------------- cases
CaseStatus = Literal["open", "escalated", "closed"]


class CaseNoteIn(BaseModel):
    subject_type: Literal["account", "transaction"]
    subject_id: str = Field(min_length=1, max_length=40)
    body: str = Field(min_length=1, max_length=4000)
    status: CaseStatus = "open"
    author: str = Field("analyst", min_length=1, max_length=60)


class CaseNoteUpdate(BaseModel):
    status: CaseStatus | None = None
    body: str | None = Field(None, min_length=1, max_length=4000)


class CaseNoteOut(Orm):
    id: int
    dataset_id: str
    subject_type: str
    subject_id: str
    status: str
    author: str
    body: str
    created_at: datetime


# ----------------------------------------------------------------- graph
class GraphNode(BaseModel):
    id: str
    risk: float
    kind: str | None = None
    label: int | None = None
    is_center: bool = False
    degree: int = 0
    flagged_tx: int = 0
    illicit_tx: int = 0


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    count: int
    total_amount: float
    max_risk: float
    flagged: int
    illicit: int
    first_time: float
    last_time: float
    tx_ids: list[str]


class NetworkOut(BaseModel):
    center: str
    depth: int
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    truncated: bool
    total_reachable: int


class HopOut(BaseModel):
    tx_id: str
    source: str
    target: str
    amount: float
    timestamp: float
    risk: float | None
    label: int | None
