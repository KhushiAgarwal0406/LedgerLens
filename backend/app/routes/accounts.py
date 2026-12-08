"""Module 7a - Account Investigation."""

from __future__ import annotations

from collections import defaultdict
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.deps import DatasetDep, DbDep, OptModelDep
from app.errors import ApiError
from app.models import Account, CaseNote, Dataset
from app.schemas import CaseNoteOut
from app.services import graph_service

router = APIRouter(prefix="/api/accounts", tags=["accounts"])


def _require_accounts(ds: Dataset) -> None:
    if ds.kind != "synthetic":
        raise ApiError(400, "no_accounts", "The Elliptic dataset has no account entities; "
                                           "its nodes are transactions. Use /api/transactions and /api/graph.")


def _stats(bundle, acct: str, edge_risk, flagged) -> dict:
    g = bundle.graph
    out_e, in_e = g.out_edges(acct), g.in_edges(acct)
    all_e = out_e + in_e
    times = [e.timestamp for e in all_e]
    return {
        "out_count": len(out_e), "in_count": len(in_e),
        "out_volume": sum(e.amount for e in out_e), "in_volume": sum(e.amount for e in in_e),
        "counterparties": len(set(g.neighbors(acct, "both"))),
        "flagged_tx": sum(1 for e in all_e if flagged.get(e.edge_id)),
        "illicit_tx": sum(1 for e in all_e if bundle.tx_meta[e.edge_id]["label"] == 1),
        "max_risk": max((edge_risk.get(e.edge_id, 0.0) for e in all_e), default=0.0),
        "first_seen": min(times) if times else None, "last_seen": max(times) if times else None,
    }


@router.get("")
def list_accounts(
    db: DbDep, ds: DatasetDep, mv: OptModelDep,
    q: Annotated[str | None, Query(max_length=40)] = None,
    account_type: Annotated[str | None, Query(max_length=30)] = None,
    sort: Literal["risk", "flagged", "volume", "degree"] = "flagged",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=200)] = 50,
):
    _require_accounts(ds)
    bundle = graph_service.get_graph(db, ds)
    edge_risk, node_risk, flagged = graph_service.risk_maps(db, mv.id if mv else None, bundle)
    g = bundle.graph
    agg: dict[str, dict] = defaultdict(lambda: {"flagged": 0, "volume": 0.0, "degree": 0})
    for e in g.edges():
        f = 1 if flagged.get(e.edge_id) else 0
        for n in (e.source, e.target):
            a = agg[n]
            a["flagged"] += f
            a["volume"] += e.amount
            a["degree"] += 1
    rows = []
    for n in g.nodes():
        if q and q.lower() not in str(n).lower():
            continue
        typ = bundle.node_meta.get(n, {}).get("account_type")
        if account_type and typ != account_type:
            continue
        a = agg[n]
        rows.append({"account_id": n, "account_type": typ, "max_risk": node_risk.get(n, 0.0),
                     "flagged_tx": a["flagged"], "volume": a["volume"], "degree": a["degree"]})
    key = {"risk": "max_risk", "flagged": "flagged_tx", "volume": "volume", "degree": "degree"}[sort]
    rows.sort(key=lambda r: (-r[key], -r["max_risk"], r["account_id"]))
    start = (page - 1) * page_size
    return {"items": rows[start:start + page_size], "total": len(rows), "page": page, "page_size": page_size}


@router.get("/{account_id}")
def account_detail(account_id: str, db: DbDep, ds: DatasetDep, mv: OptModelDep):
    _require_accounts(ds)
    acc = db.scalar(select(Account).where(Account.dataset_id == ds.id, Account.account_id == account_id))
    if acc is None:
        raise ApiError(404, "account_not_found", f"Account '{account_id}' not found")
    bundle = graph_service.get_graph(db, ds)
    edge_risk, node_risk, flagged = graph_service.risk_maps(db, mv.id if mv else None, bundle)
    g = bundle.graph
    stats = _stats(bundle, account_id, edge_risk, flagged)

    # per-period activity and risk
    timeline: dict[int, dict] = {}
    cps: dict[str, dict] = {}
    patterns: dict[str, dict] = {}
    for direction, edges in (("out", g.out_edges(account_id)), ("in", g.in_edges(account_id))):
        for e in edges:
            m = bundle.tx_meta[e.edge_id]
            t = timeline.setdefault(m["time_step"], {"time_step": m["time_step"], "in": 0.0, "out": 0.0,
                                                     "count": 0, "max_risk": 0.0, "flagged": 0})
            t[direction] += e.amount
            t["count"] += 1
            r = edge_risk.get(e.edge_id, 0.0)
            t["max_risk"] = max(t["max_risk"], r)
            t["flagged"] += 1 if flagged.get(e.edge_id) else 0
            other = e.target if direction == "out" else e.source
            c = cps.setdefault(other, {"account_id": other, "sent": 0.0, "received": 0.0, "count": 0,
                                       "max_risk": 0.0, "flagged": 0})
            c["sent" if direction == "out" else "received"] += e.amount
            c["count"] += 1
            c["max_risk"] = max(c["max_risk"], r)
            c["flagged"] += 1 if flagged.get(e.edge_id) else 0
            if m["pattern_type"]:
                patterns.setdefault(m["pattern_type"], {"pattern_type": m["pattern_type"], "transactions": 0})
                patterns[m["pattern_type"]]["transactions"] += 1
    top_cps = sorted(cps.values(), key=lambda c: (-c["flagged"], -c["max_risk"], -(c["sent"] + c["received"])))[:15]
    for c in top_cps:
        c["account_type"] = bundle.node_meta.get(c["account_id"], {}).get("account_type")
    notes = db.scalars(select(CaseNote).where(CaseNote.dataset_id == ds.id, CaseNote.subject_type == "account",
                                              CaseNote.subject_id == account_id).order_by(CaseNote.created_at.desc()))
    return {
        "account": {"account_id": acc.account_id, "account_type": acc.account_type, "opened_at": acc.opened_at,
                    "generator_mule_flag": acc.is_mule},
        "stats": stats,
        "risk": node_risk.get(account_id, 0.0),
        "timeline": sorted(timeline.values(), key=lambda t: t["time_step"]),
        "counterparties": top_cps,
        "ground_truth_patterns": sorted(patterns.values(), key=lambda p: -p["transactions"]),
        "case_notes": [CaseNoteOut.model_validate(n) for n in notes],
    }
