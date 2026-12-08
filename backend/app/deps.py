"""Shared FastAPI dependencies."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.errors import ApiError
from app.models import Dataset, ModelVersion
from app.services import ml_service

DbDep = Annotated[Session, Depends(get_db)]

DATASET_IDS = ("synthetic", "elliptic")


def get_dataset(db: DbDep, dataset: Annotated[str, Query(pattern="^(synthetic|elliptic)$")] = "synthetic") -> Dataset:
    ds = db.get(Dataset, dataset)
    if ds is None:
        hint = ("python -m scripts.bootstrap" if dataset == "synthetic"
                else "python -m scripts.bootstrap --elliptic /path/to/elliptic_bitcoin_dataset")
        raise ApiError(404, "dataset_not_loaded", f"Dataset '{dataset}' is not loaded", {"hint": hint})
    return ds


DatasetDep = Annotated[Dataset, Depends(get_dataset)]


def get_model(db: DbDep, ds: DatasetDep, model_id: Annotated[int | None, Query(ge=1)] = None) -> ModelVersion:
    mv = ml_service.resolve_model(db, ds.id, model_id)
    if mv is None:
        if model_id is not None:
            raise ApiError(404, "model_not_found", f"Model {model_id} does not belong to dataset '{ds.id}'")
        raise ApiError(409, "no_model", f"No trained model registered for dataset '{ds.id}'",
                       {"hint": "python -m scripts.bootstrap"})
    return mv


ModelDep = Annotated[ModelVersion, Depends(get_model)]


def optional_model(db: DbDep, ds: DatasetDep, model_id: Annotated[int | None, Query(ge=1)] = None) -> ModelVersion | None:
    try:
        return get_model(db, ds, model_id)
    except ApiError as e:
        if e.code == "no_model":
            return None
        raise


OptModelDep = Annotated[ModelVersion | None, Depends(optional_model)]
