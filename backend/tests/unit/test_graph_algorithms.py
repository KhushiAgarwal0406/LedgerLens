"""Graph algorithms are checked against NetworkX, used as an independent oracle.

Random directed multigraphs (with self-loops and parallel edges) are generated
from fixed seeds, so every failure is reproducible.
"""

from __future__ import annotations

import itertools
import math
import random

import networkx as nx
import pytest

from app.graph import algorithms as alg
from app.graph.structures import DuplicateEdgeError, NodeNotFoundError, TransactionGraph

SEEDS = range(25)


def random_graph(seed: int, n: int = 30, m: int = 60, self_loops: bool = True):
    rng = random.Random(seed)
    g = TransactionGraph()
    G = nx.MultiDiGraph()
    for i in range(n):
        g.add_node(i)
        G.add_node(i)
    for k in range(m):
        u, v = rng.randrange(n), rng.randrange(n)
        if u == v and not self_loops:
            continue
        amt = round(rng.uniform(1, 1000), 2)
        ts = rng.randrange(0, 10_000)
        g.add_edge(f"e{k}", u, v, amt, ts)
        G.add_edge(u, v, key=f"e{k}", amount=amt, timestamp=ts)
    return g, G


def canon_cycle(c):
    i = c.index(min(c))
    return tuple(c[i:] + c[:i])


# ------------------------------------------------------------------- BFS / DFS
@pytest.mark.parametrize("seed", SEEDS)
def test_bfs_reachable_matches_networkx(seed):
    g, G = random_graph(seed)
    for s in range(0, 30, 7):
        assert alg.bfs_reachable(g, s) == nx.single_source_shortest_path_length(G, s)
        assert alg.bfs_reachable(g, s, direction="in") == nx.single_source_shortest_path_length(
            G.reverse(copy=False), s
        )


@pytest.mark.parametrize("seed", SEEDS)
def test_bfs_max_depth(seed):
    g, G = random_graph(seed)
    assert alg.bfs_reachable(g, 0, max_depth=2) == nx.single_source_shortest_path_length(G, 0, cutoff=2)


@pytest.mark.parametrize("seed", SEEDS)
def test_bfs_shortest_path_is_minimum_hops(seed):
    g, G = random_graph(seed)
    for s, t in itertools.product(range(0, 30, 6), range(1, 30, 7)):
        path = alg.bfs_shortest_path(g, s, t)
        if nx.has_path(G, s, t):
            assert path is not None
            assert path[0] == s and path[-1] == t
            assert len(path) - 1 == nx.shortest_path_length(G, s, t)
            assert all(G.has_edge(a, b) for a, b in zip(path, path[1:]))
        else:
            assert path is None


@pytest.mark.parametrize("seed", SEEDS)
def test_dfs_preorder_matches_networkx_order(seed):
    g, G = random_graph(seed)
    for s in range(0, 30, 5):
        assert alg.dfs_preorder(g, s) == list(nx.dfs_preorder_nodes(G, s))


def test_dfs_depth_limit_and_deep_chain_no_recursion_error():
    n = 5000  # deeper than CPython's default recursion limit
    g = TransactionGraph.from_edges((f"e{i}", i, i + 1) for i in range(n))
    assert len(alg.dfs_preorder(g, 0)) == n + 1
    assert alg.dfs_preorder(g, 0, max_depth=3) == [0, 1, 2, 3]
    assert alg.bfs_shortest_path(g, 0, n) == list(range(n + 1))


# ------------------------------------------------------------------ components
@pytest.mark.parametrize("seed", SEEDS)
def test_weakly_connected_components(seed):
    g, G = random_graph(seed, n=40, m=30)
    mine = {frozenset(c) for c in alg.weakly_connected_components(g)}
    ref = {frozenset(c) for c in nx.weakly_connected_components(G)}
    assert mine == ref


@pytest.mark.parametrize("seed", SEEDS)
def test_strongly_connected_components(seed):
    g, G = random_graph(seed, n=40, m=70)
    mine = {frozenset(c) for c in alg.strongly_connected_components(g)}
    ref = {frozenset(c) for c in nx.strongly_connected_components(G)}
    assert mine == ref


def test_components_sorted_largest_first():
    g = TransactionGraph.from_edges([("a", 1, 2), ("b", 2, 3), ("c", 9, 10)], nodes=[42])
    sizes = [len(c) for c in alg.weakly_connected_components(g)]
    assert sizes == sorted(sizes, reverse=True) == [3, 2, 1]


# ---------------------------------------------------------------------- cycles
@pytest.mark.parametrize("seed", SEEDS)
def test_has_cycle_and_witness(seed):
    g, G = random_graph(seed, n=25, m=rng_m(seed), self_loops=seed % 2 == 0)
    cyc = alg.find_cycle(g)
    assert (cyc is not None) == (not nx.is_directed_acyclic_graph(G))
    if cyc:
        closed = cyc + [cyc[0]]
        assert all(G.has_edge(a, b) for a, b in zip(closed, closed[1:]))
        assert len(set(cyc)) == len(cyc)


def rng_m(seed):
    return 18 + seed % 15  # mixes acyclic and cyclic instances


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("k", [1, 2, 3, 5])
def test_simple_cycles_bounded_matches_networkx(seed, k):
    g, G = random_graph(seed, n=15, m=35)
    D = nx.DiGraph(G)  # parallel edges do not create new simple cycles
    mine = [canon_cycle(c) for c in alg.simple_cycles(g, max_length=k)]
    assert len(mine) == len(set(mine)), "a cycle was reported twice"
    ref = {canon_cycle(list(c)) for c in nx.simple_cycles(D, length_bound=k)}
    assert set(mine) == ref


@pytest.mark.parametrize("seed", SEEDS)
def test_focused_cycles_match_networkx_filtered(seed):
    g, G = random_graph(seed, n=15, m=35)
    D = nx.DiGraph(G)
    for f in (0, 4, 9):
        mine = [canon_cycle(c) for c in alg.simple_cycles(g, max_length=4, nodes=[f])]
        assert len(mine) == len(set(mine))
        ref = {canon_cycle(list(c)) for c in nx.simple_cycles(D, length_bound=4) if f in c}
        assert set(mine) == ref


def test_cycle_budget_reports_truncation():
    g = TransactionGraph()
    n = 12  # complete digraph: huge number of cycles
    k = 0
    for u in range(n):
        for v in range(n):
            if u != v:
                g.add_edge(f"e{k}", u, v)
                k += 1
    cycles, truncated = alg.bounded_simple_cycles(g, max_length=6, budget=500)
    assert truncated and len(cycles) > 0
    _, truncated = alg.bounded_simple_cycles(g, max_length=2)
    assert truncated is False


def brute_force_temporal_cycles(g, node, k, window):
    out = set()
    stack = [([e], {node, e.target}) for e in g.out_edges(node)]
    while stack:
        chain, seen = stack.pop()
        last = chain[-1]
        if last.target == node:
            if last.timestamp - chain[0].timestamp <= window:
                out.add(tuple(e.edge_id for e in chain))
            continue
        if len(chain) >= k:
            continue
        for e in g.out_edges(last.target):
            if e.timestamp > last.timestamp and (e.target == node or e.target not in seen):
                stack.append((chain + [e], seen | {e.target}))
    return out


@pytest.mark.parametrize("seed", SEEDS)
def test_temporal_cycles_match_brute_force(seed):
    g, _ = random_graph(seed, n=8, m=30)
    for node in range(8):
        for k, window in [(3, 10_000), (5, 4_000)]:
            mine = {tuple(e.edge_id for e in c) for c in alg.temporal_cycles(g, node, k, window, limit=10**6)}
            assert mine == brute_force_temporal_cycles(g, node, k, window)


def test_temporal_cycle_ignores_backwards_loop():
    g = TransactionGraph.from_edges([("1", "A", "B", 5, 10), ("2", "B", "C", 5, 20), ("3", "C", "A", 5, 15)])
    assert alg.simple_cycles(g) != []
    assert alg.temporal_cycles(g, "A") == []


def test_simple_cycles_focus_and_limit():
    g = TransactionGraph.from_edges(
        [("1", "A", "B"), ("2", "B", "A"), ("3", "C", "D"), ("4", "D", "E"), ("5", "E", "C")]
    )
    assert {canon_cycle(c) for c in alg.simple_cycles(g, nodes=["D"])} == {("C", "D", "E")}
    assert len(alg.simple_cycles(g, limit=1)) == 1
    with pytest.raises(ValueError):
        alg.simple_cycles(g, max_length=0)


# -------------------------------------------------------------------- dijkstra
@pytest.mark.parametrize("seed", SEEDS)
def test_dijkstra_matches_networkx(seed):
    g, G = random_graph(seed)
    D = nx.DiGraph()
    D.add_nodes_from(G)
    for u, v, d in G.edges(data=True):
        w = d["amount"]
        if not D.has_edge(u, v) or D[u][v]["weight"] > w:
            D.add_edge(u, v, weight=w)
    for s, t in [(0, 5), (3, 17), (10, 29), (7, 7)]:
        res = alg.dijkstra_path(g, s, t, weight=lambda e: e.amount)
        if nx.has_path(D, s, t):
            assert res is not None
            assert res.cost == pytest.approx(nx.dijkstra_path_length(D, s, t))
            assert sum(e.amount for e in res.edges) == pytest.approx(res.cost)
            assert res.nodes[0] == s and res.nodes[-1] == t
        else:
            assert res is None


def test_dijkstra_unit_weights_equal_bfs_hops():
    g, _ = random_graph(3)
    for t in range(30):
        bfs = alg.bfs_shortest_path(g, 0, t)
        dj = alg.dijkstra_path(g, 0, t, weight=lambda e: 1)
        assert (bfs is None) == (dj is None)
        if bfs:
            assert len(bfs) - 1 == dj.cost


def test_dijkstra_rejects_negative_weights():
    g = TransactionGraph.from_edges([("a", 1, 2, -5.0)])
    with pytest.raises(ValueError):
        alg.dijkstra_path(g, 1, 2, weight=lambda e: e.amount)


# ------------------------------------------------------------- temporal paths
def brute_force_earliest_arrival(g, s, t, start):
    """Enumerate every simple edge-path; keep time-respecting ones."""
    best = math.inf
    stack = [(s, start, {s}, True)]
    while stack:
        u, time, seen, first = stack.pop()
        for e in g.out_edges(u):
            ok = e.timestamp >= time if first else e.timestamp > time
            if not ok or e.target in seen:
                continue
            if e.target == t:
                best = min(best, e.timestamp)
            else:
                stack.append((e.target, e.timestamp, seen | {e.target}, False))
    return best


@pytest.mark.parametrize("seed", SEEDS)
def test_earliest_arrival_matches_brute_force(seed):
    g, _ = random_graph(seed, n=9, m=22, self_loops=False)
    for s, t in itertools.product(range(3), range(3, 9)):
        res = alg.earliest_arrival_path(g, s, t, start_time=0)
        expected = brute_force_earliest_arrival(g, s, t, 0)
        if expected == math.inf:
            assert res is None
        else:
            assert res is not None and res.arrival_time == expected
            times = [e.timestamp for e in res.edges]
            assert all(a < b for a, b in zip(times, times[1:]))
            assert res.nodes[0] == s and res.nodes[-1] == t


def test_temporal_path_rejects_backwards_in_time_route():
    # A->B at t=10, B->C at t=5: BFS says reachable, but money can't do that.
    g = TransactionGraph.from_edges([("1", "A", "B", 100, 10), ("2", "B", "C", 100, 5)])
    assert alg.bfs_shortest_path(g, "A", "C") == ["A", "B", "C"]
    assert alg.earliest_arrival_path(g, "A", "C") is None


# ------------------------------------------------------------ layering chains
def test_layering_chain_detected_and_maximal():
    h = 3600
    g = TransactionGraph.from_edges(
        [
            ("1", "S", "M1", 10000, 0),
            ("2", "M1", "M2", 9800, 2 * h),
            ("3", "M2", "M3", 9650, 5 * h),
            ("4", "M3", "D", 9500, 9 * h),
            ("n1", "M2", "X", 25, 6 * h),  # unrelated small payment
            ("n2", "D", "Y", 300, 10 * h),  # amount change -> chain ends at D
        ]
    )
    chains = alg.find_layering_chains(g, min_hops=3)
    assert [c.nodes for c in chains] == [["S", "M1", "M2", "M3", "D"]]
    assert chains[0].hops == 4


def test_layering_respects_gap_and_tolerance():
    g = TransactionGraph.from_edges(
        [("1", "A", "B", 1000, 0), ("2", "B", "C", 990, 10), ("3", "C", "D", 980, 10**9)]
    )
    assert alg.find_layering_chains(g, min_hops=3) == []
    assert len(alg.find_layering_chains(g, min_hops=2)) == 1
    with pytest.raises(ValueError):
        alg.find_layering_chains(g, min_hops=3, max_hops=2)


# ----------------------------------------------------------------- ego network
def test_ego_network_cap_and_priority():
    g = TransactionGraph()
    for i in range(50):
        g.add_edge(f"e{i}", "hub", f"n{i}")
    risk = {f"n{i}": i for i in range(50)}
    kept = alg.ego_network(g, "hub", depth=2, max_nodes=6, priority=lambda n: risk.get(n, 0))
    assert len(kept) == 6 and "hub" in kept
    assert kept - {"hub"} == {f"n{i}" for i in range(45, 50)}


# ----------------------------------------------------------------- edge cases
def test_missing_nodes_raise():
    g = TransactionGraph.from_edges([("a", 1, 2)])
    for fn in (
        lambda: alg.bfs_reachable(g, 99),
        lambda: alg.bfs_shortest_path(g, 1, 99),
        lambda: alg.dfs_preorder(g, 99),
        lambda: alg.dijkstra_path(g, 99, 1, weight=lambda e: 1),
        lambda: alg.earliest_arrival_path(g, 1, 99),
        lambda: alg.ego_network(g, 99),
    ):
        with pytest.raises(NodeNotFoundError):
            fn()


def test_disconnected_graph():
    g = TransactionGraph.from_edges([("a", 1, 2), ("b", 3, 4)])
    assert alg.bfs_shortest_path(g, 1, 4) is None
    assert alg.dijkstra_path(g, 1, 4, weight=lambda e: 1) is None
    assert len(alg.weakly_connected_components(g)) == 2


def test_empty_graph():
    g = TransactionGraph()
    assert alg.weakly_connected_components(g) == []
    assert alg.strongly_connected_components(g) == []
    assert alg.has_cycle(g) is False
    assert alg.simple_cycles(g) == []
    assert alg.find_layering_chains(g) == []


def test_duplicate_transaction_rejected():
    g = TransactionGraph()
    g.add_edge("tx1", "A", "B", 10)
    with pytest.raises(DuplicateEdgeError):
        g.add_edge("tx1", "A", "B", 10)
    assert g.number_of_edges() == 1


def test_parallel_edges_kept():
    g = TransactionGraph.from_edges([("1", "A", "B", 5), ("2", "A", "B", 7)])
    assert len(g.edges_between("A", "B")) == 2
    assert list(g.successors("A")) == ["B"]
    res = alg.dijkstra_path(g, "A", "B", weight=lambda e: e.amount)
    assert res.cost == 5 and res.edges[0].edge_id == "1"


def test_self_loop_is_cycle():
    g = TransactionGraph.from_edges([("1", "A", "A")])
    assert alg.find_cycle(g) == ["A"]
    assert alg.simple_cycles(g) == [["A"]]
