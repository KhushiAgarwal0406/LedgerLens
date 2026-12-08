"""Case notes on accounts and transactions (investigation workflow)."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Query, Response
from sqlalchemy import select

from app.deps import DatasetDep, DbDep
from app.errors import ApiError
from app.models import Account, CaseNote, Transaction
from app.schemas import CaseNoteIn, CaseNoteOut, CaseNoteUpdate

router = APIRouter(prefix="/api/cases", tags=["cases"])


@router.get("", response_model=list[CaseNoteOut])
def list_notes(
    db: DbDep, ds: DatasetDep,
    subject_type: Literal["account", "transaction"] | None = None,
    subject_id: Annotated[str | None, Query(max_length=40)] = None,
    status: Literal["open", "escalated", "closed"] | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
):
    q = select(CaseNote).where(CaseNote.dataset_id == ds.id)
    if subject_type:
        q = q.where(CaseNote.subject_type == subject_type)
    if subject_id:
        q = q.where(CaseNote.subject_id == subject_id)
    if status:
        q = q.where(CaseNote.status == status)
    return list(db.scalars(q.order_by(CaseNote.created_at.desc(), CaseNote.id.desc()).limit(limit)))


@router.post("", response_model=CaseNoteOut, status_code=201)
def create_note(body: CaseNoteIn, db: DbDep, ds: DatasetDep):
    if body.subject_type == "account":
        exists = db.scalar(select(Account.id).where(Account.dataset_id == ds.id, Account.account_id == body.subject_id))
    else:
        exists = db.scalar(select(Transaction.id).where(Transaction.dataset_id == ds.id,
                                                        Transaction.tx_id == body.subject_id))
    if not exists:
        raise ApiError(404, f"{body.subject_type}_not_found", f"{body.subject_type} '{body.subject_id}' not found")
    note = CaseNote(dataset_id=ds.id, **body.model_dump())
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


def _get(db, ds, note_id: int) -> CaseNote:
    note = db.get(CaseNote, note_id)
    if note is None or note.dataset_id != ds.id:
        raise ApiError(404, "case_not_found", f"Case note {note_id} not found")
    return note


@router.patch("/{note_id}", response_model=CaseNoteOut)
def update_note(note_id: int, body: CaseNoteUpdate, db: DbDep, ds: DatasetDep):
    note = _get(db, ds, note_id)
    if body.status is None and body.body is None:
        raise ApiError(422, "validation_error", "Nothing to update")
    if body.status is not None:
        note.status = body.status
    if body.body is not None:
        note.body = body.body
    db.commit()
    db.refresh(note)
    return note


@router.delete("/{note_id}", status_code=204)
def delete_note(note_id: int, db: DbDep, ds: DatasetDep):
    db.delete(_get(db, ds, note_id))
    db.commit()
    return Response(status_code=204)
