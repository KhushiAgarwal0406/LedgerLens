"""Temporal reachability (app/graph/tracing.py) against a brute-force oracle and
against the existing earliest_arrival_path."""

from __future__ import annotations

import itertools
import math
import random

import pytest

from app.graph import algorithms as alg
from app.graph import tracing
from app.graph.structures import NodeNotFoundError, TransactionGraph


def random_temporal_graph(seed: int, n: int = 9, m: int = 28) -> TransactionGraph:
    rng = random.Random(seed)
    g = TransactionGraph()
    for i in range(n):
        g.add_node(i)
    for k in range(m):
        u, v = rng.randrange(n), rng.randrange(n)
        g.add_edge(f"e{k}", u, v, 1.0, float(rng.randrange(12)))  # ties on purpose
    return g


def brute_forward(g, src, start, end, max_hops):
    """Enumerate every time-respecting walk without repeated edges; keep min arrival."""
    best: dict = {}

    def walk(node, t, hops, used):
        if max_hops is not None and hops >= max_hops:
            return
        for e in g.out_edges(node):
            if e.edge_id in used or e.timestamp > end:
                continue
            ok = e.timestamp >= start if hops == 0 else e.timestamp > t
            if ok and e.target != src:
                if e.timestamp < best.get(e.target, (math.inf,))[0]:
                    best[e.target] = (e.timestamp, hops + 1)
                walk(e.target, e.timestamp, hops + 1, used | {e.edge_id})

    walk(src, start, 0, frozenset())
    return {k: v[0] for k, v in best.items()}


def brute_backward(g, dst, end, start, max_hops):
    best: dict = {}

    def walk(node, t, hops, used):
        if max_hops is not None and hops >= max_hops:
            return
        for e in g.in_edges(node):
            if e.edge_id in used or e.timestamp < start:
                continue
            ok = e.timestamp <= end if hops == 0 else e.timestamp < t
            if ok and e.source != dst:
                if e.timestamp > best.get(e.source, -math.inf):
                    best[e.source] = e.timestamp
                walk(e.source, e.timestamp, hops + 1, used | {e.edge_id})

    walk(dst, end, 0, frozenset())
    return best


@pytest.mark.parametrize("seed", range(25))
def test_forward_matches_brute_force(seed):
    g = random_temporal_graph(seed)
    for src, (start, end) in itertools.product(range(3), [(-math.inf, math.inf), (3.0, 9.0)]):
        reach = tracing.temporal_reach_forward(g, src, start, end)
        got = {n: r.time for n, r in reach.items() if n != src}
        assert got == brute_forward(g, src, start, end, None)


@pytest.mark.parametrize("seed", range(25))
def test_backward_matches_brute_force(seed):
    g = random_temporal_graph(seed)
    for dst, (start, end) in itertools.product(range(3), [(-math.inf, math.inf), (2.0, 8.0)]):
        reach = tracing.temporal_reach_backward(g, dst, end, start)
        got = {n: r.time for n, r in reach.items() if n != dst}
        assert got == brute_backward(g, dst, end, start, None)


@pytest.mark.parametrize("seed", range(15))
def test_forward_agrees_with_earliest_arrival_path(seed):
    g = random_temporal_graph(seed)
    reach = tracing.temporal_reach_forward(g, 0)
    for v in g.nodes():
        if v == 0:
            continue
        p = alg.earliest_arrival_path(g, 0, v)
        assert (p is None) == (v not in reach)
        if p is not None:
            assert p.arrival_time == reach[v].time


@pytest.mark.parametrize("seed", range(15))
def test_paths_are_valid_and_time_increasing(seed):
    g = random_temporal_graph(seed)
    fwd = tracing.temporal_reach_forward(g, 1)
    for n in fwd:
        path = tracing.path_to(fwd, n, forward=True)
        assert len(path) == fwd[n].hops
        if path:
            assert path[0].source == 1 and path[-1].target == n
            assert all(a.target == b.source and a.timestamp < b.timestamp for a, b in zip(path, path[1:]))
    bwd = tracing.temporal_reach_backward(g, 1)
    for n in bwd:
        path = tracing.path_to(bwd, n, forward=False)
        if path:
            assert path[0].source == n and path[-1].target == 1
            assert all(a.target == b.source and a.timestamp < b.timestamp for a, b in zip(path, path[1:]))


def test_time_blocks_reach_that_bfs_allows():
    # A pays B at t=5, B paid C at t=1: BFS says C reachable, money cannot get there.
    g = TransactionGraph.from_edges([("1", "A", "B", 10, 5), ("2", "B", "C", 10, 1)])
    assert "C" in alg.bfs_reachable(g, "A")
    assert "C" not in tracing.temporal_reach_forward(g, "A")
    assert "A" not in tracing.temporal_reach_backward(g, "C")


def test_max_hops_and_missing_node():
    g = TransactionGraph.from_edges([(str(i), i, i + 1, 1, i) for i in range(10)])
    assert max(r.hops for r in tracing.temporal_reach_forward(g, 0, max_hops=3).values()) == 3
    assert max(r.hops for r in tracing.temporal_reach_backward(g, 10, max_hops=2).values()) == 2
    with pytest.raises(NodeNotFoundError):
        tracing.temporal_reach_forward(g, "nope")


def test_deep_chain_no_recursion_limit():
    g = TransactionGraph.from_edges([(str(i), i, i + 1, 1, i) for i in range(5000)])
    assert tracing.temporal_reach_forward(g, 0)[5000].hops == 5000
    assert len(tracing.path_to(tracing.temporal_reach_backward(g, 5000), 0, forward=False)) == 5000
