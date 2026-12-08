"""Modules 3 and 6 - Network Explorer and Transaction Tracing.

Every endpoint calls the from-scratch algorithms in app/graph/algorithms.py
and app/graph/tracing.py; nothing here re-implements graph logic.
"""

from __future__ import annotations

import math
import time
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, Field

from app.config import get_settings
from app.deps import DatasetDep, DbDep, OptModelDep
from app.errors import ApiError
from app.graph import algorithms as alg
from app.graph import tracing
from app.graph.structures import Edge, TransactionGraph
from app.schemas import GraphEdge, GraphNode, HopOut, NetworkOut
from app.services import graph_service

router = APIRouter(prefix="/api/graph", tags=["graph"])

DAY = 86400.0


class Ctx:
    """Graph + risk lookups for one request."""

    def __init__(self, db, ds, mv):
        self.ds = ds
        self.bundle = graph_service.get_graph(db, ds)
        self.g: TransactionGraph = self.bundle.graph
        self.edge_risk, self.node_risk, self.flagged = graph_service.risk_maps(db, mv.id if mv else None, self.bundle)
        self.mv = mv

    def require(self, node: str) -> None:
        if not self.g.has_node(node):
            raise ApiError(404, "node_not_found", f"'{node}' is not a node of the {self.ds.id} graph")

    def label_of(self, e: Edge) -> int | None:
        if self.bundle.kind == "synthetic":
            return self.bundle.tx_meta[e.edge_id]["label"]
        return None

    def hop(self, e: Edge) -> HopOut:
        return HopOut(tx_id=e.edge_id, source=str(e.source), target=str(e.target), amount=e.amount,
                      timestamp=e.timestamp, risk=self.edge_risk.get(e.edge_id), label=self.label_of(e))

    def node(self, n, center=None) -> GraphNode:
        if self.bundle.kind == "synthetic":
            kind = self.bundle.node_meta.get(n, {}).get("account_type")
            label = None
        else:
            kind = "transaction"
            label = self.bundle.node_meta.get(n, {}).get("label")
        return GraphNode(id=str(n), risk=self.node_risk.get(n, 0.0), kind=kind, label=label, is_center=n == center)

    def aggregate(self, nodes: set, center=None, min_risk: float = 0.0) -> tuple[list[GraphNode], list[GraphEdge]]:
        """Induced subgraph with parallel edges merged into one visual edge per ordered pair."""
        pairs: dict[tuple, dict] = {}
        deg: dict = {}
        ftx: dict = {}
        itx: dict = {}
        for u in nodes:
            for v in self.g.successors(u):
                if v not in nodes:
                    continue
                for e in self.g.edges_between(u, v):
                    r = self.edge_risk.get(e.edge_id, 0.0)
                    f = 1 if self.flagged.get(e.edge_id) else 0
                    il = 1 if self.label_of(e) == 1 else 0
                    p = pairs.setdefault((u, v), {"count": 0, "total_amount": 0.0, "max_risk": 0.0, "flagged": 0,
                                                  "illicit": 0, "first_time": math.inf, "last_time": -math.inf,
                                                  "tx_ids": []})
                    p["count"] += 1
                    p["total_amount"] += e.amount
                    p["max_risk"] = max(p["max_risk"], r)
                    p["flagged"] += f
                    p["illicit"] += il
                    p["first_time"] = min(p["first_time"], e.timestamp)
                    p["last_time"] = max(p["last_time"], e.timestamp)
                    if len(p["tx_ids"]) < 20:
                        p["tx_ids"].append(e.edge_id)
                    for n in (u, v):
                        deg[n] = deg.get(n, 0) + 1
                        ftx[n] = ftx.get(n, 0) + f
                        itx[n] = itx.get(n, 0) + il
        edges = [GraphEdge(id=f"{u}->{v}", source=str(u), target=str(v), **p)
                 for (u, v), p in pairs.items() if p["max_risk"] >= min_risk or u == center or v == center]
        out_nodes = []
        for n in nodes:
            gn = self.node(n, center)
            gn.degree, gn.flagged_tx, gn.illicit_tx = deg.get(n, 0), ftx.get(n, 0), itx.get(n, 0)
            out_nodes.append(gn)
        out_nodes.sort(key=lambda x: (not x.is_center, -x.risk))
        return out_nodes, edges


def _to_epoch(v: str | None, kind: str) -> float | None:
    """Accept ISO datetimes (synthetic) or integer time steps (elliptic)."""
    if v is None or v == "":
        return None
    if kind != "synthetic":
        try:
            return float(int(v))
        except ValueError as exc:
            raise ApiError(422, "validation_error", "Elliptic times are integer time steps (1-49)") from exc
    try:
        dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ApiError(422, "validation_error", f"Invalid datetime '{v}' (use ISO 8601)") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


# --------------------------------------------------------------------------- network explorer
@router.get("/network", response_model=NetworkOut)
def network(
    db: DbDep, ds: DatasetDep, mv: OptModelDep,
    center: Annotated[str, Query(min_length=1, max_length=40)],
    depth: Annotated[int, Query(ge=1, le=3)] = 2,
    max_nodes: Annotated[int, Query(ge=5, le=400)] = 120,
    min_risk: Annotated[float, Query(ge=0, le=1)] = 0.0,
):
    """Ego network (BFS layers, risk-prioritised truncation) around a node."""
    c = Ctx(db, ds, mv)
    c.require(center)
    max_nodes = min(max_nodes, get_settings().max_graph_nodes)
    reachable = alg.bfs_reachable(c.g, center, "both", max_depth=depth)
    nodes = alg.ego_network(c.g, center, depth=depth, max_nodes=max_nodes,
                            priority=lambda n: c.node_risk.get(n, 0.0))
    ns, es = c.aggregate(nodes, center, min_risk)
    return NetworkOut(center=center, depth=depth, nodes=ns, edges=es, truncated=len(nodes) < len(reachable),
                      total_reachable=len(reachable))


class SubgraphIn(BaseModel):
    nodes: list[str] = Field(min_length=1, max_length=400)


@router.post("/subgraph")
def subgraph(body: SubgraphIn, db: DbDep, ds: DatasetDep, mv: OptModelDep):
    """Induced subgraph for an explicit node set (e.g. a component or a chain)."""
    c = Ctx(db, ds, mv)
    missing = [n for n in body.nodes if not c.g.has_node(n)]
    if missing:
        raise ApiError(404, "node_not_found", f"{len(missing)} node(s) not in graph", {"missing": missing[:20]})
    ns, es = c.aggregate(set(body.nodes))
    return {"nodes": ns, "edges": es}


@router.get("/stats")
def graph_stats(db: DbDep, ds: DatasetDep, mv: OptModelDep):
    """Whole-graph structure: WCC, SCC (Tarjan), and cycle existence (three-colour DFS)."""
    c = Ctx(db, ds, mv)
    t0 = time.perf_counter()
    wcc = alg.weakly_connected_components(c.g)
    t1 = time.perf_counter()
    scc = alg.strongly_connected_components(c.g)
    t2 = time.perf_counter()
    witness = alg.find_cycle(c.g)
    t3 = time.perf_counter()
    wsz = sorted((len(x) for x in wcc), reverse=True)
    ssz = sorted((len(x) for x in scc), reverse=True)
    return {
        "nodes": c.g.number_of_nodes(), "edges": c.g.number_of_edges(),
        "wcc": {"count": len(wcc), "largest": wsz[0] if wsz else 0, "sizes": wsz[:20],
                "singletons": sum(1 for s in wsz if s == 1)},
        "scc": {"count": len(scc), "largest": ssz[0] if ssz else 0, "sizes": ssz[:20],
                "nontrivial": sum(1 for s in ssz if s > 1)},
        "has_cycle": witness is not None, "cycle_witness": [str(n) for n in (witness or [])][:20],
        "timings_ms": {"wcc": round((t1 - t0) * 1e3, 1), "scc": round((t2 - t1) * 1e3, 1),
                       "cycle_check": round((t3 - t2) * 1e3, 1)},
    }


@router.get("/components")
def components(
    db: DbDep, ds: DatasetDep, mv: OptModelDep,
    scope: Literal["flagged", "all"] = "flagged",
    kind: Literal["weak", "strong"] = "weak",
    min_size: Annotated[int, Query(ge=2, le=1000)] = 3,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
):
    """Clusters of accounts. scope=flagged runs the algorithms on the subgraph of
    model-flagged transactions only, which isolates suspicious rings."""
    c = Ctx(db, ds, mv)
    if scope == "flagged":
        if mv is None:
            raise ApiError(409, "no_model", "scope=flagged needs a trained model")
        g = graph_service.flagged_subgraph(db, mv.id, c.bundle)
    else:
        g = c.g
    t0 = time.perf_counter()
    comps = alg.weakly_connected_components(g) if kind == "weak" else alg.strongly_connected_components(g)
    ms = (time.perf_counter() - t0) * 1e3
    rows = []
    for comp in comps:
        if len(comp) < min_size:
            continue
        sub_edges = [e for n in comp for e in g.out_edges(n) if e.target in comp]
        patt: dict[str, int] = {}
        if c.bundle.kind == "synthetic":
            for e in sub_edges:
                p = c.bundle.tx_meta[e.edge_id]["pattern_type"]
                if p:
                    patt[p] = patt.get(p, 0) + 1
        rows.append({
            "size": len(comp), "edges": len(sub_edges),
            "volume": sum(e.amount for e in sub_edges),
            "max_risk": max((c.edge_risk.get(e.edge_id, 0.0) for e in sub_edges), default=0.0),
            "mean_risk": (sum(c.edge_risk.get(e.edge_id, 0.0) for e in sub_edges) / len(sub_edges)) if sub_edges else 0,
            "illicit_edges": sum(1 for e in sub_edges if c.label_of(e) == 1),
            "has_cycle": alg.find_cycle(g, comp) is not None,
            "ground_truth_patterns": patt,
            "nodes": sorted(str(n) for n in comp)[:get_settings().max_graph_nodes],
        })
    rows.sort(key=lambda r: (-r["size"], -r["max_risk"]))
    return {"scope": scope, "kind": kind, "graph_nodes": g.number_of_nodes(), "graph_edges": g.number_of_edges(),
            "total_components": len(comps), "listed": len(rows), "elapsed_ms": round(ms, 1),
            "components": rows[:limit]}


# --------------------------------------------------------------------------- cycles and chains
@router.get("/cycles")
def cycles(
    db: DbDep, ds: DatasetDep, mv: OptModelDep,
    node: Annotated[str, Query(min_length=1, max_length=40)],
    mode: Literal["temporal", "structural"] = "temporal",
    max_length: Annotated[int, Query(ge=2, le=8)] = 5,
    window_days: Annotated[float, Query(gt=0, le=90)] = 14,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    """Round-trips through `node`. temporal = every hop later in time (money really
    comes back); structural = loops in the graph ignoring time (bounded, budgeted)."""
    c = Ctx(db, ds, mv)
    c.require(node)
    t0 = time.perf_counter()
    out = []
    truncated = False
    if mode == "temporal":
        window = window_days * (DAY if c.bundle.kind == "synthetic" else 1.0)
        found = alg.temporal_cycles(c.g, node, max_length=max_length, max_window=window, limit=limit)
        truncated = len(found) >= limit
        for edges in found:
            hops = [c.hop(e) for e in edges]
            out.append({"nodes": [str(edges[0].source)] + [str(e.target) for e in edges], "hops": hops,
                        "total_amount": sum(e.amount for e in edges),
                        "duration": edges[-1].timestamp - edges[0].timestamp,
                        "max_risk": max((h.risk or 0) for h in hops)})
    else:
        found, truncated = alg.bounded_simple_cycles(c.g, max_length=max_length, limit=limit, nodes=[node],
                                                     budget=200_000)
        for cyc in found:
            hops = []
            for u, v in zip(cyc, cyc[1:] + cyc[:1]):
                par = c.g.edges_between(u, v)
                best = max(par, key=lambda e: c.edge_risk.get(e.edge_id, 0.0))
                hops.append(c.hop(best))
            out.append({"nodes": [str(n) for n in cyc] + [str(cyc[0])], "hops": hops,
                        "total_amount": sum(h.amount for h in hops), "duration": None,
                        "max_risk": max((h.risk or 0) for h in hops)})
    out.sort(key=lambda x: -x["max_risk"])
    return {"node": node, "mode": mode, "cycles": out, "truncated": truncated,
            "elapsed_ms": round((time.perf_counter() - t0) * 1e3, 1)}


@router.get("/chains")
def chains(
    db: DbDep, ds: DatasetDep, mv: OptModelDep,
    node: Annotated[str | None, Query(max_length=40)] = None,
    min_hops: Annotated[int, Query(ge=2, le=10)] = 3,
    max_hops: Annotated[int, Query(ge=2, le=12)] = 8,
    amount_tolerance: Annotated[float, Query(gt=0, le=0.9)] = 0.15,
    max_gap_hours: Annotated[float, Query(gt=0, le=720)] = 72,
    min_amount: Annotated[float, Query(ge=0)] = 1000,
    limit: Annotated[int, Query(ge=1, le=300)] = 50,
):
    """Layering chains: funds passed on hop after hop, each soon after the last,
    with nearly the same amount (minus a fee)."""
    if min_hops > max_hops:
        raise ApiError(422, "validation_error", "min_hops must be <= max_hops")
    c = Ctx(db, ds, mv)
    if c.bundle.kind != "synthetic":
        raise ApiError(400, "not_applicable", "Layering detection needs amounts; Elliptic edges carry none")
    if node:
        c.require(node)
    t0 = time.perf_counter()
    found = alg.find_layering_chains(c.g, min_hops=min_hops, max_hops=max_hops, amount_tolerance=amount_tolerance,
                                     max_gap=max_gap_hours * 3600, limit=limit,
                                     start_nodes=[node] if node else None, min_amount=min_amount,
                                     growth_tolerance=0.02)
    res = []
    for ch in found:
        hops = [c.hop(e) for e in ch.edges]
        res.append({"nodes": [str(n) for n in ch.nodes], "hops": hops, "length": ch.hops,
                    "start_amount": ch.edges[0].amount, "end_amount": ch.edges[-1].amount,
                    "duration_hours": (ch.edges[-1].timestamp - ch.edges[0].timestamp) / 3600,
                    "max_risk": max((h.risk or 0) for h in hops),
                    "illicit_hops": sum(1 for h in hops if h.label == 1)})
    res.sort(key=lambda r: (-r["length"], -r["max_risk"]))
    return {"chains": res, "truncated": len(found) >= limit, "elapsed_ms": round((time.perf_counter() - t0) * 1e3, 1)}


# --------------------------------------------------------------------------- paths and tracing
@router.get("/paths")
def paths(
    db: DbDep, ds: DatasetDep, mv: OptModelDep,
    source: Annotated[str, Query(min_length=1, max_length=40)],
    target: Annotated[str, Query(min_length=1, max_length=40)],
    start: Annotated[str | None, Query(description="ISO datetime (synthetic) or time step (elliptic)")] = None,
):
    """Three routes from source to target, side by side:
    fewest hops (BFS, ignores time), earliest arrival (time-respecting) and
    most suspicious (Dijkstra with weight 1 - risk + 0.05)."""
    c = Ctx(db, ds, mv)
    c.require(source)
    c.require(target)
    if source == target:
        raise ApiError(422, "validation_error", "source and target must differ")
    start_t = _to_epoch(start, c.bundle.kind)

    def best_edge(u, v):
        return max(c.g.edges_between(u, v), key=lambda e: c.edge_risk.get(e.edge_id, 0.0))

    t0 = time.perf_counter()
    bfs = alg.bfs_shortest_path(c.g, source, target)
    t1 = time.perf_counter()
    temporal = alg.earliest_arrival_path(c.g, source, target, start_time=start_t if start_t is not None else -math.inf)
    t2 = time.perf_counter()
    dj = alg.dijkstra_path(c.g, source, target, weight=lambda e: max(0.0, 1.0 - c.edge_risk.get(e.edge_id, 0.0)) + 0.05)
    t3 = time.perf_counter()

    def fmt(hops: list[HopOut] | None, extra: dict) -> dict | None:
        if hops is None:
            return None
        times = [h.timestamp for h in hops]
        return {"nodes": [hops[0].source] + [h.target for h in hops] if hops else [], "hops": hops,
                "length": len(hops), "time_respecting": all(a < b for a, b in zip(times, times[1:])),
                "max_risk": max((h.risk or 0) for h in hops) if hops else 0, **extra}

    return {
        "source": source, "target": target,
        "fewest_hops": fmt([c.hop(best_edge(u, v)) for u, v in zip(bfs, bfs[1:])] if bfs else None,
                           {"algorithm": "BFS", "elapsed_ms": round((t1 - t0) * 1e3, 2)}),
        "earliest_arrival": fmt([c.hop(e) for e in temporal.edges] if temporal else None,
                                {"algorithm": "earliest-arrival scan", "elapsed_ms": round((t2 - t1) * 1e3, 2)}),
        "most_suspicious": fmt([c.hop(e) for e in dj.edges] if dj else None,
                               {"algorithm": "Dijkstra (w = 1 - risk + 0.05)", "cost": dj.cost if dj else None,
                                "elapsed_ms": round((t3 - t2) * 1e3, 2)}),
    }


@router.get("/trace")
def trace(
    db: DbDep, ds: DatasetDep, mv: OptModelDep,
    node: Annotated[str, Query(min_length=1, max_length=40)],
    direction: Literal["forward", "backward"] = "forward",
    start: Annotated[str | None, Query()] = None,
    end: Annotated[str | None, Query()] = None,
    max_hops: Annotated[int, Query(ge=1, le=10)] = 4,
    limit: Annotated[int, Query(ge=1, le=300)] = 120,
):
    """Follow the money: time-respecting reach from (forward) or to (backward) a node.

    Compared with plain BFS reachability over the same hop limit, which ignores time."""
    c = Ctx(db, ds, mv)
    c.require(node)
    s, e = _to_epoch(start, c.bundle.kind), _to_epoch(end, c.bundle.kind)
    t0 = time.perf_counter()
    if direction == "forward":
        reach = tracing.temporal_reach_forward(c.g, node, s if s is not None else -math.inf,
                                               e if e is not None else math.inf, max_hops=max_hops)
    else:
        reach = tracing.temporal_reach_backward(c.g, node, e if e is not None else math.inf,
                                                s if s is not None else -math.inf, max_hops=max_hops)
    t1 = time.perf_counter()
    static = alg.bfs_reachable(c.g, node, "out" if direction == "forward" else "in", max_depth=max_hops)
    dfs = alg.dfs_preorder(c.g, node, "out" if direction == "forward" else "in", max_depth=2)
    t2 = time.perf_counter()

    items = []
    for n, r in reach.items():
        if n == node:
            continue
        path = tracing.path_to(reach, n, forward=direction == "forward")
        hops = [c.hop(x) for x in path]
        items.append({"node": str(n), "time": r.time, "hops": r.hops, "via": c.hop(r.via),
                      "path_max_risk": max((h.risk or 0) for h in hops), "path": hops,
                      "node_risk": c.node_risk.get(n, 0.0)})
    items.sort(key=lambda x: (-x["path_max_risk"], x["hops"]))
    shown = items[:limit]
    # the tree is the union of the shown routes (every hop, so intermediate nodes are included)
    tree_edges = {h.tx_id: h for i in shown for h in i["path"]}
    keep = {node} | {h.source for h in tree_edges.values()} | {h.target for h in tree_edges.values()}
    tree_nodes = [c.node(n, node).model_dump() for n in keep]
    return {
        "node": node, "direction": direction, "max_hops": max_hops,
        "temporal_reach": len(reach) - 1, "static_reach": len(static) - 1,
        "dfs_preview": [str(x) for x in dfs[:30]],
        "items": shown, "truncated": len(items) > limit,
        "tree": {"nodes": tree_nodes, "edges": list(tree_edges.values())},
        "elapsed_ms": {"temporal": round((t1 - t0) * 1e3, 1), "static": round((t2 - t1) * 1e3, 1)},
    }
