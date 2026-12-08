"""Build TransactionGraph instances from tabular data."""

from __future__ import annotations

import pandas as pd

from app.utils.timeutil import to_epoch_seconds

from .structures import TransactionGraph


def account_graph_from_frame(tx: pd.DataFrame, accounts: pd.DataFrame | None = None) -> TransactionGraph:
    """Account-level graph: nodes = accounts, edges = transactions.

    Expects columns tx_id, sender, receiver, amount, timestamp.
    Timestamps are stored as POSIX seconds so the temporal algorithms can
    compare them cheaply. Duplicate tx_ids raise DuplicateEdgeError.

    Time O(V + E).
    """
    g = TransactionGraph()
    if accounts is not None:
        for row in accounts.itertuples(index=False):
            g.add_node(row.account_id, account_type=getattr(row, "account_type", None))
    ts = to_epoch_seconds(tx["timestamp"])
    for tx_id, s, r, amt, t, ttype in zip(
        tx["tx_id"], tx["sender"], tx["receiver"], tx["amount"], ts, tx.get("tx_type", [None] * len(tx))
    ):
        g.add_edge(str(tx_id), s, r, float(amt), float(t), tx_type=ttype)
    return g


def flow_graph_from_edgelist(edges: pd.DataFrame, nodes=None, time_step: dict | None = None) -> TransactionGraph:
    """Transaction-flow graph (Elliptic): nodes = transactions, edges = flows.

    Elliptic edges carry no amount. The edge "timestamp" is the time step of
    the source transaction, so time-respecting queries still work at
    time-step resolution.
    """
    g = TransactionGraph()
    for n in nodes if nodes is not None else []:
        g.add_node(n)
    src_col, dst_col = edges.columns[:2]
    for i, (s, d) in enumerate(zip(edges[src_col], edges[dst_col])):
        g.add_edge(f"f{i}", s, d, 0.0, float(time_step.get(s, 0)) if time_step else 0.0)
    return g
