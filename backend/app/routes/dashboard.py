"""Module 1 - Financial Intelligence Dashboard."""

from __future__ import annotations

from collections import Counter

from fastapi import APIRouter
from sqlalchemy import Integer, case, cast, func, select

from app.deps import DatasetDep, DbDep, OptModelDep
from app.models import Account, CaseNote, Prediction, Transaction
from app.routes.common import model_out, tx_out, tx_select
from app.services import graph_service

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/dashboard")
def dashboard(db: DbDep, ds: DatasetDep, mv: OptModelDep):
    mid = mv.id if mv else -1
    base = tx_select(ds.id, mid).subquery()
    flagged_i = case((base.c.flagged.is_(True), 1), else_=0)
    illicit_i = case((base.c.label == 1, 1), else_=0)
    k = db.execute(select(
        func.count(), func.coalesce(func.sum(base.c.amount), 0.0), func.coalesce(func.sum(flagged_i), 0),
        func.coalesce(func.sum(illicit_i), 0),
        func.coalesce(func.sum(case((base.c.flagged.is_(True), base.c.amount), else_=0.0)), 0.0),
        func.count(func.distinct(base.c.time_step)), func.coalesce(func.sum(case((base.c.label == -1, 1), else_=0)), 0),
    )).one()
    n_accounts = db.scalar(select(func.count()).select_from(Account).where(Account.dataset_id == ds.id)) or 0
    open_cases = db.scalar(select(func.count()).select_from(CaseNote).where(
        CaseNote.dataset_id == ds.id, CaseNote.status != "closed")) or 0

    daily = [
        {"time_step": r.time_step, "count": r.n, "volume": float(r.vol or 0), "flagged": int(r.fl or 0),
         "illicit": int(r.il or 0), "mean_risk": float(r.mr) if r.mr is not None else None}
        for r in db.execute(select(base.c.time_step, func.count().label("n"), func.sum(base.c.amount).label("vol"),
                                   func.sum(flagged_i).label("fl"), func.sum(illicit_i).label("il"),
                                   func.avg(base.c.score).label("mr"))
                            .group_by(base.c.time_step).order_by(base.c.time_step))
    ]

    bins = [0] * 20
    for b, n in db.execute(select(cast(Prediction.score * 20, Integer).label("b"), func.count())
                           .where(Prediction.model_version_id == mid).group_by("b")):
        bins[min(int(b), 19)] += n
    histogram = [{"from": i / 20, "to": (i + 1) / 20, "count": c} for i, c in enumerate(bins)]

    by_type = [
        {"tx_type": r.tx_type or "flow", "count": r.n, "volume": float(r.vol or 0), "flagged": int(r.fl or 0)}
        for r in db.execute(select(base.c.tx_type, func.count().label("n"), func.sum(base.c.amount).label("vol"),
                                   func.sum(flagged_i).label("fl")).group_by(base.c.tx_type)
                            .order_by(func.count().desc()))
    ]

    # detection by planted pattern type, on the held-out test period only
    patterns = [
        {"pattern_type": r.pattern_type, "transactions": r.n, "flagged": int(r.fl or 0),
         "detection_rate": (int(r.fl or 0) / r.n) if r.n else None}
        for r in db.execute(select(base.c.pattern_type, func.count().label("n"), func.sum(flagged_i).label("fl"))
                            .where(base.c.pattern_type.is_not(None), base.c.split == "test")
                            .group_by(base.c.pattern_type).order_by(base.c.pattern_type))
    ]

    top_accounts = []
    if mv is not None and ds.kind == "synthetic":
        bundle = graph_service.get_graph(db, ds)
        edge_risk, node_risk, flagged = graph_service.risk_maps(db, mv.id, bundle)
        fcount: Counter = Counter()
        for e in bundle.graph.edges():
            if flagged.get(e.edge_id):
                fcount[e.source] += 1
                fcount[e.target] += 1
        ranked = sorted(fcount.items(), key=lambda kv: (-kv[1], -node_risk.get(kv[0], 0)))[:8]
        top_accounts = [{"account_id": a, "flagged_tx": c, "max_risk": node_risk.get(a, 0.0),
                         "account_type": bundle.node_meta.get(a, {}).get("account_type")} for a, c in ranked]

    order = Transaction.timestamp.desc() if ds.kind == "synthetic" else Transaction.time_step.desc()
    alerts = []
    if mv is not None:
        q = tx_select(ds.id, mv.id).where(Prediction.flagged.is_(True)).order_by(order, Prediction.score.desc())
        alerts = [tx_out(r) for r in db.execute(q.limit(10))]

    return {
        "dataset": ds.id,
        "model": model_out(mv) if mv else None,
        "kpis": {
            "transactions": k[0], "volume": float(k[1]), "flagged": int(k[2]), "labelled_illicit": int(k[3]),
            "flagged_volume": float(k[4]), "periods": int(k[5]), "unknown_labels": int(k[6]),
            "accounts": n_accounts, "open_cases": open_cases,
            "alert_rate": (int(k[2]) / k[0]) if k[0] else 0.0,
        },
        "daily": daily,
        "risk_histogram": histogram,
        "by_type": by_type,
        "patterns": patterns,
        "top_accounts": top_accounts,
        "recent_alerts": alerts,
    }
