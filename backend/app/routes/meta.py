"""Health, datasets and model registry."""

from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select, text

from app.deps import DatasetDep, DbDep
from app.errors import ApiError
from app.models import Dataset, ModelVersion
from app.routes.common import model_out
from app.schemas import DatasetOut, ModelOut

router = APIRouter(prefix="/api", tags=["meta"])


@router.get("/health")
def health(db: DbDep):
    db.execute(text("SELECT 1"))
    loaded = [d for (d,) in db.execute(select(Dataset.id))]
    return {"status": "ok", "database": db.bind.dialect.name, "datasets": loaded}


@router.get("/datasets", response_model=list[DatasetOut])
def datasets(db: DbDep):
    out = []
    for d in db.scalars(select(Dataset).order_by(Dataset.id.desc())):
        out.append(DatasetOut(id=d.id, kind=d.kind, name=d.name, disclaimer=d.disclaimer, node_count=d.node_count,
                              edge_count=d.edge_count, loaded_at=d.loaded_at, is_real=d.kind == "elliptic",
                              graph_kind="account" if d.kind == "synthetic" else "transaction-flow"))
    return out


@router.get("/models", response_model=list[ModelOut])
def models(db: DbDep, ds: DatasetDep):
    rows = db.scalars(select(ModelVersion).where(ModelVersion.dataset_id == ds.id)
                      .order_by(ModelVersion.version, ModelVersion.algorithm))
    return [model_out(m) for m in rows]


@router.post("/models/{model_id}/activate", response_model=ModelOut)
def activate(model_id: int, db: DbDep, ds: DatasetDep):
    """Make a model the default for risk scores shown across the application."""
    target = db.get(ModelVersion, model_id)
    if target is None or target.dataset_id != ds.id:
        raise ApiError(404, "model_not_found", f"Model {model_id} not found in dataset '{ds.id}'")
    for m in db.scalars(select(ModelVersion).where(ModelVersion.dataset_id == ds.id)):
        m.is_active = m.id == model_id
    db.commit()
    db.refresh(target)
    return model_out(target)
