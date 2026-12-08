"""Builds and caches the in-memory TransactionGraph for a dataset.

synthetic  nodes = accounts, edges = transactions (amount, timestamp)
elliptic   nodes = transactions, edges = BTC flows (timestamp = time step)

Graphs are rebuilt when the dataset is reloaded (keyed by `loaded_at`).
Risk lookups (per edge and per node) come from the predictions of a model
and are cached per model version.
"""

from __future__ import annotations

import threading
from datetime import timezone
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.graph.structures import TransactionGraph
from app.models import Dataset, Prediction, Transaction, TxFlowEdge

_lock = threading.Lock()


@dataclass
class GraphBundle:
    graph: TransactionGraph
    kind: str
    # synthetic: tx_id -> db row data; elliptic: tx_id -> (time_step, label)
    tx_meta: dict[str, dict] = field(default_factory=dict)
    node_meta: dict[str, dict] = field(default_factory=dict)


_graphs: dict[tuple[str, str], GraphBundle] = {}
_risk: dict[int, tuple[dict[str, float], dict[str, float], dict[str, bool]]] = {}
_flagged_graphs: dict[int, TransactionGraph] = {}


def clear() -> None:
    with _lock:
        _graphs.clear()
        _risk.clear()
        _flagged_graphs.clear()


def get_graph(db: Session, ds: Dataset) -> GraphBundle:
    key = (ds.id, ds.loaded_at.isoformat())
    with _lock:
        if key in _graphs:
            return _graphs[key]
    bundle = _build(db, ds)
    with _lock:
        for k in [k for k in _graphs if k[0] == ds.id]:
            del _graphs[k]
        _graphs[key] = bundle
    return bundle


def _build(db: Session, ds: Dataset) -> GraphBundle:
    g = TransactionGraph()
    if ds.kind == "synthetic":
        from app.models import Account

        node_meta = {}
        for a in db.execute(select(Account.account_id, Account.account_type, Account.opened_at)
                            .where(Account.dataset_id == ds.id)):
            g.add_node(a.account_id, account_type=a.account_type)
            node_meta[a.account_id] = {"account_type": a.account_type}
        rows = db.execute(
            select(Transaction.tx_id, Transaction.sender, Transaction.receiver, Transaction.amount,
                   Transaction.timestamp, Transaction.tx_type, Transaction.label, Transaction.pattern_type,
                   Transaction.time_step)
            .where(Transaction.dataset_id == ds.id).order_by(Transaction.timestamp, Transaction.id)
        ).all()
        meta = {}
        for r in rows:
            t = r.timestamp if r.timestamp.tzinfo else r.timestamp.replace(tzinfo=timezone.utc)
            ts = t.timestamp()
            g.add_edge(r.tx_id, r.sender, r.receiver, float(r.amount), ts, tx_type=r.tx_type)
            meta[r.tx_id] = {"label": r.label, "pattern_type": r.pattern_type, "tx_type": r.tx_type,
                             "time_step": r.time_step}
        return GraphBundle(g, ds.kind, meta, node_meta)
    # elliptic: transaction-flow graph
    steps = {}
    node_meta = {}
    for r in db.execute(select(Transaction.tx_id, Transaction.time_step, Transaction.label)
                        .where(Transaction.dataset_id == ds.id)):
        g.add_node(r.tx_id)
        steps[r.tx_id] = r.time_step
        node_meta[r.tx_id] = {"time_step": r.time_step, "label": r.label}
    for i, (s, d) in enumerate(db.execute(select(TxFlowEdge.src_tx, TxFlowEdge.dst_tx)
                                          .where(TxFlowEdge.dataset_id == ds.id))):
        g.add_edge(f"f{i}", s, d, 0.0, float(steps.get(s, 0)))
    return GraphBundle(g, ds.kind, {}, node_meta)


def risk_maps(db: Session, model_version_id: int | None, bundle: GraphBundle):
    """(edge_risk by edge/tx id, node_risk by node, edge_flagged) for a model.

    synthetic: edge risk = transaction score; node risk = max score of the
               account's transactions (sent or received).
    elliptic:  node risk = transaction score; edge risk = max of its endpoints.
    """
    if model_version_id is None:
        return {}, {}, {}
    with _lock:
        if model_version_id in _risk:
            return _risk[model_version_id]
    rows = db.execute(
        select(Transaction.tx_id, Prediction.score, Prediction.flagged)
        .join(Prediction, Prediction.transaction_id == Transaction.id)
        .where(Prediction.model_version_id == model_version_id)
    ).all()
    score = {r.tx_id: r.score for r in rows}
    flagged = {r.tx_id: r.flagged for r in rows}
    g = bundle.graph
    if bundle.kind == "synthetic":
        edge_risk = score
        node_risk: dict[str, float] = {}
        for e in g.edges():
            s = score.get(e.edge_id, 0.0)
            for n in (e.source, e.target):
                if s > node_risk.get(n, 0.0):
                    node_risk[n] = s
    else:
        node_risk = score
        edge_risk = {e.edge_id: max(score.get(e.source, 0.0), score.get(e.target, 0.0)) for e in g.edges()}
        flagged = {e.edge_id: flagged.get(e.source, False) or flagged.get(e.target, False) for e in g.edges()}
    val = (edge_risk, node_risk, flagged)
    with _lock:
        _risk[model_version_id] = val
    return val


def flagged_subgraph(db: Session, model_version_id: int, bundle: GraphBundle) -> TransactionGraph:
    """Graph made only of edges the model flagged (used to surface suspicious clusters)."""
    with _lock:
        if model_version_id in _flagged_graphs:
            return _flagged_graphs[model_version_id]
    _, _, flagged = risk_maps(db, model_version_id, bundle)
    sub = TransactionGraph()
    for e in bundle.graph.edges():
        if flagged.get(e.edge_id):
            sub.add_edge(e.edge_id, e.source, e.target, e.amount, e.timestamp, **e.attrs)
    with _lock:
        _flagged_graphs[model_version_id] = sub
    return sub
