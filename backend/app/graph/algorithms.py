"""Graph algorithms for transaction intelligence, implemented from scratch.

Every function works on :class:`TransactionGraph`. NetworkX is never imported
here; the test suite uses it only as an independent oracle.

Notation used in the complexity notes
    V  number of nodes (accounts or transactions)
    E  number of edges (transactions or flows)
    b  branching factor (average out-degree) of the explored region
    d  depth limit of a bounded search
    C  number of cycles reported

All traversals are iterative (explicit queue/stack), never recursive.
CPython's default recursion limit is about 1000 frames, and a payment chain
or a large connected component can easily be deeper than that.
"""

from __future__ import annotations

import heapq
import itertools
import math
from collections import deque
from dataclasses import dataclass
from typing import Callable, Hashable, Iterable, Optional

from .structures import Edge, NodeNotFoundError, TransactionGraph

Node = Hashable

# ---------------------------------------------------------------------------
# 1. Breadth-first search
# ---------------------------------------------------------------------------


def bfs_reachable(
    g: TransactionGraph,
    source: Node,
    direction: str = "out",
    max_depth: Optional[int] = None,
) -> dict[Node, int]:
    """All nodes reachable from `source`, mapped to their hop distance.

    BFS explores the graph in layers using a FIFO queue, so the first time a
    node is discovered it is at its minimum number of hops from the source.

    Use: "Which accounts could money from X have reached?"
    (direction='out'), "which accounts could have funded X?" (direction='in').

    Time  O(V + E): each node is enqueued at most once, and each adjacency
          list is scanned at most once.
    Space O(V) for the distance map and queue.
    """
    g.require(source)
    dist: dict[Node, int] = {source: 0}
    queue: deque[Node] = deque([source])
    while queue:
        u = queue.popleft()
        if max_depth is not None and dist[u] >= max_depth:
            continue
        for v in g.neighbors(u, direction):
            if v not in dist:
                dist[v] = dist[u] + 1
                queue.append(v)
    return dist


def bfs_shortest_path(
    g: TransactionGraph, source: Node, target: Node, direction: str = "out"
) -> Optional[list[Node]]:
    """Minimum-hop path from `source` to `target`, or None if unreachable.

    Same layered search as `bfs_reachable`, plus a parent pointer per node.
    The search stops as soon as the target is discovered, and the path is
    rebuilt by following parent pointers backwards.

    Time  O(V + E) worst case (it often stops earlier).
    Space O(V) for parents and queue.
    """
    g.require(source)
    g.require(target)
    if source == target:
        return [source]
    parent: dict[Node, Optional[Node]] = {source: None}
    queue: deque[Node] = deque([source])
    while queue:
        u = queue.popleft()
        for v in g.neighbors(u, direction):
            if v in parent:
                continue
            parent[v] = u
            if v == target:
                return _rebuild(parent, target)
            queue.append(v)
    return None


def _rebuild(parent: dict[Node, Optional[Node]], target: Node) -> list[Node]:
    path = [target]
    while (p := parent[path[-1]]) is not None:
        path.append(p)
    path.reverse()
    return path


# ---------------------------------------------------------------------------
# 2. Depth-first search
# ---------------------------------------------------------------------------


def dfs_preorder(
    g: TransactionGraph,
    source: Node,
    direction: str = "out",
    max_depth: Optional[int] = None,
) -> list[Node]:
    """Nodes in depth-first pre-order from `source`.

    The explicit stack holds an iterator for each node on the current path,
    which produces exactly the same order as the textbook recursive DFS
    (neighbours are visited in adjacency order) without recursion limits.

    Use: exploring a network branch-by-branch, e.g. following one chain of
    payments as deep as it goes before backtracking.

    Time  O(V + E).
    Space O(V) for the visited set and stack (stack depth <= longest path).
    """
    g.require(source)
    visited = {source}
    order = [source]
    stack = [(source, iter(g.neighbors(source, direction)))]
    while stack:
        node, children = stack[-1]
        if max_depth is not None and len(stack) > max_depth:
            stack.pop()
            continue
        for child in children:
            if child not in visited:
                visited.add(child)
                order.append(child)
                stack.append((child, iter(g.neighbors(child, direction))))
                break
        else:  # iterator exhausted: backtrack
            stack.pop()
    return order


# ---------------------------------------------------------------------------
# 3. Connected components
# ---------------------------------------------------------------------------


def weakly_connected_components(g: TransactionGraph) -> list[set[Node]]:
    """Groups of nodes connected when edge direction is ignored.

    Runs a BFS (over successors and predecessors) from every node that has
    not been assigned to a component yet. Largest components come first.

    Use: isolating clusters of accounts that interact with each other.

    Time  O(V + E): every node and edge is processed once across all BFS runs.
    Space O(V).
    """
    seen: set[Node] = set()
    components: list[set[Node]] = []
    for start in g.nodes():
        if start in seen:
            continue
        comp = set(bfs_reachable(g, start, direction="both"))
        seen |= comp
        components.append(comp)
    components.sort(key=len, reverse=True)
    return components


def strongly_connected_components(g: TransactionGraph) -> list[set[Node]]:
    """Strongly connected components (Tarjan's algorithm, iterative).

    In an SCC every account can reach every other account by following edge
    direction, so money can circulate inside it. Any directed cycle lies
    entirely within a single SCC, which makes SCCs a cheap filter before
    the more expensive job of listing cycles.

    Tarjan's idea: run DFS and give each node an index (discovery order) and
    a low-link (smallest index reachable from its DFS subtree through at most
    one back edge). A node whose low-link equals its own index is the root of
    an SCC, which is then popped off a separate stack.

    Time  O(V + E).
    Space O(V).
    """
    index_of: dict[Node, int] = {}
    low: dict[Node, int] = {}
    on_stack: set[Node] = set()
    scc_stack: list[Node] = []
    result: list[set[Node]] = []
    counter = itertools.count()

    for root in g.nodes():
        if root in index_of:
            continue
        idx = next(counter)
        index_of[root] = low[root] = idx
        scc_stack.append(root)
        on_stack.add(root)
        work = [(root, iter(g.successors(root)))]
        while work:
            node, children = work[-1]
            advanced = False
            for child in children:
                if child not in index_of:
                    idx = next(counter)
                    index_of[child] = low[child] = idx
                    scc_stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(g.successors(child))))
                    advanced = True
                    break
                if child in on_stack:
                    low[node] = min(low[node], index_of[child])
            if advanced:
                continue
            work.pop()
            if work:  # propagate low-link to the DFS parent
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index_of[node]:
                comp: set[Node] = set()
                while True:
                    w = scc_stack.pop()
                    on_stack.discard(w)
                    comp.add(w)
                    if w == node:
                        break
                result.append(comp)
    result.sort(key=len, reverse=True)
    return result


# ---------------------------------------------------------------------------
# 4. Cycle detection
# ---------------------------------------------------------------------------

_WHITE, _GREY, _BLACK = 0, 1, 2


def find_cycle(g: TransactionGraph, nodes: Optional[Iterable[Node]] = None) -> Optional[list[Node]]:
    """Return one directed cycle as a node list (e.g. [a, b, c] for a->b->c->a),
    or None if the graph (or the subgraph reachable from `nodes`) is acyclic.

    Three-colour DFS:
      WHITE = not visited, GREY = on the current DFS path, BLACK = finished.
    An edge to a GREY node is a back edge, which closes a cycle.

    Time  O(V + E).  Space O(V).
    """
    color: dict[Node, int] = {}
    parent: dict[Node, Node] = {}
    starts = g.nodes() if nodes is None else list(nodes)
    for start in starts:
        g.require(start)
        if color.get(start, _WHITE) != _WHITE:
            continue
        color[start] = _GREY
        stack = [(start, iter(g.successors(start)))]
        while stack:
            node, children = stack[-1]
            for child in children:
                c = color.get(child, _WHITE)
                if c == _WHITE:
                    color[child] = _GREY
                    parent[child] = node
                    stack.append((child, iter(g.successors(child))))
                    break
                if c == _GREY:  # back edge node -> child closes a cycle
                    cycle = [node]
                    while cycle[-1] != child:
                        cycle.append(parent[cycle[-1]])
                    cycle.reverse()
                    return cycle
            else:
                color[node] = _BLACK
                stack.pop()
    return None


def has_cycle(g: TransactionGraph) -> bool:
    """True if the graph has at least one directed cycle. O(V + E)."""
    return find_cycle(g) is not None


def simple_cycles(
    g: TransactionGraph,
    max_length: int = 6,
    limit: Optional[int] = None,
    nodes: Optional[Iterable[Node]] = None,
    budget: Optional[int] = None,
) -> list[list[Node]]:
    """List simple directed cycles with at most `max_length` nodes.

    Convenience wrapper around :func:`bounded_simple_cycles` that returns only
    the cycles. See that function for the method and complexity.
    """
    return bounded_simple_cycles(g, max_length, limit, nodes, budget)[0]


def bounded_simple_cycles(
    g: TransactionGraph,
    max_length: int = 6,
    limit: Optional[int] = None,
    nodes: Optional[Iterable[Node]] = None,
    budget: Optional[int] = None,
) -> tuple[list[list[Node]], bool]:
    """Enumerate simple directed cycles of length <= `max_length`.

    Returns (cycles, truncated). `truncated` is True if `limit` or `budget`
    (maximum DFS expansions) stopped the search early. In that case the
    caller must present the result as partial.

    Use: round-tripping. Money leaves an account and comes back to it
    through intermediaries (A -> B -> C -> A).

    Method
      1. Compute SCCs. A cycle never crosses two SCCs, so each SCC is searched
         on its own and single-node SCCs (no self-loop) are skipped.
      2a. Whole-graph mode (`nodes` is None): order the nodes of each SCC.
          For each node s, run a depth-bounded DFS that only visits nodes
          ordered *after* s, and record a cycle whenever an edge returns to
          s. Each cycle is therefore found exactly once, rooted at its
          smallest node.
      2b. Focused mode (`nodes` given): run the bounded DFS only from the focus
          nodes, inside their own SCC. Duplicates (a cycle through two focus
          nodes) are removed with a canonical rotation. This avoids searching
          the whole graph when an investigator asks about one account.

    Time  O(V + E) for the SCCs plus O(S * b^(k-1)) for the search, where S is
          the number of start nodes and k = max_length. The number of simple
          cycles can be exponential, so k, `limit` and `budget` keep the cost
          bounded for interactive use. On large, dense graphs prefer
          :func:`temporal_cycles`, which also enforces time order.
    Space O(k) for the current path, plus the output.
    """
    if max_length < 1:
        raise ValueError("max_length must be >= 1")
    focus: Optional[list[Node]] = None
    if nodes is not None:
        focus = list(dict.fromkeys(nodes))
        for n in focus:
            g.require(n)

    cycles: list[list[Node]] = []
    seen: set[tuple] = set()
    steps = 0

    def emit(cycle: list[Node]) -> bool:
        """Record a cycle; return True when the limit is reached."""
        if focus is not None:
            key = _canonical_rotation(cycle)
            if key in seen:
                return False
            seen.add(key)
        cycles.append(cycle)
        return limit is not None and len(cycles) >= limit

    comp_of: dict[Node, int] = {}
    comps = strongly_connected_components(g)
    for i, comp in enumerate(comps):
        for n in comp:
            comp_of[n] = i

    if focus is None:
        starts: list[tuple[Node, set[Node], Optional[dict[Node, int]]]] = []
        for comp in comps:
            ordered = [n for n in g.nodes() if n in comp]
            rank = {n: i for i, n in enumerate(ordered)}
            starts.extend((s, comp, rank) for s in ordered)
    else:
        starts = [(f, comps[comp_of[f]], None) for f in focus]

    for s, comp, rank in starts:
        if s in g.successors(s) and emit([s]):  # self-loop
            return cycles, True
        if len(comp) == 1:
            continue
        s_rank = rank[s] if rank is not None else -1
        path = [s]
        on_path = {s}
        stack = [iter(g.successors(s))]
        while stack:
            advanced = False
            for v in stack[-1]:
                if v == s:
                    if len(path) > 1 and emit(list(path)):
                        return cycles, True
                    continue
                if v in on_path or v not in comp:
                    continue
                if rank is not None and rank[v] <= s_rank:
                    continue
                if len(path) >= max_length:
                    continue
                steps += 1
                if budget is not None and steps > budget:
                    return cycles, True
                path.append(v)
                on_path.add(v)
                stack.append(iter(g.successors(v)))
                advanced = True
                break
            if not advanced:
                stack.pop()
                on_path.discard(path.pop())
    return cycles, False


def _canonical_rotation(cycle: list[Node]) -> tuple:
    keys = [repr(n) for n in cycle]
    i = keys.index(min(keys))
    return tuple(cycle[i:] + cycle[:i])


def temporal_cycles(
    g: TransactionGraph,
    node: Node,
    max_length: int = 6,
    max_window: float = 14 * 24 * 3600,
    limit: int = 100,
    amount_tolerance: Optional[float] = None,
) -> list[list[Edge]]:
    """Time-respecting cycles through `node`: transaction sequences
    node -> a -> b -> ... -> node, where each transaction happens strictly
    after the previous one and the whole loop finishes within `max_window`
    seconds of the first transfer.

    This is the investigative definition of round-tripping. A structural
    cycle whose transfers run backwards in time is not money coming back.

    The search runs over *edges* (individual transactions), not neighbour
    sets, because parallel transactions at different times lead to
    different continuations. The time constraints prune the search very
    strongly, which is why this works on the full graph.

    If `amount_tolerance` is set, every hop must stay within that relative
    distance of the previous hop's amount (value is preserved round the
    loop). This separates round-tripping from everyday back-and-forth
    payments.

    Time  O(D * b_t^(k-1)), where D = out-degree of `node`, b_t = number of
          out-transactions inside the time window (usually small) and
          k = max_length.
    Space O(k) plus the output.
    """
    g.require(node)
    found: list[list[Edge]] = []
    for first in g.out_edges(node):
        if first.target == node:
            found.append([first])
            if len(found) >= limit:
                return found
            continue
        deadline = first.timestamp + max_window
        chain = [first]
        on_path = {node, first.target}
        stack = [iter(g.out_edges(first.target))]
        while stack:
            advanced = False
            for e in stack[-1]:
                prev = chain[-1]
                if e.timestamp <= prev.timestamp or e.timestamp > deadline:
                    continue
                if amount_tolerance is not None and (
                    prev.amount <= 0 or abs(e.amount - prev.amount) / prev.amount > amount_tolerance
                ):
                    continue
                if e.target == node:
                    found.append(chain + [e])
                    if len(found) >= limit:
                        return found
                    continue
                if e.target in on_path or len(chain) + 1 >= max_length:
                    continue
                chain.append(e)
                on_path.add(e.target)
                stack.append(iter(g.out_edges(e.target)))
                advanced = True
                break
            if not advanced:
                stack.pop()
                on_path.discard(chain.pop().target)
    return found


# ---------------------------------------------------------------------------
# 5. Weighted shortest path
# ---------------------------------------------------------------------------

WeightFn = Callable[[Edge], float]


@dataclass
class WeightedPath:
    cost: float
    nodes: list[Node]
    edges: list[Edge]


def dijkstra_path(
    g: TransactionGraph,
    source: Node,
    target: Node,
    weight: WeightFn,
    direction: str = "out",
) -> Optional[WeightedPath]:
    """Least-cost path using Dijkstra's algorithm with a binary heap.

    `weight(edge)` must be >= 0. When two accounts have several parallel
    transactions, the cheapest one is used for that hop.

    Example weights:
      * lambda e: 1                          -> same answer as BFS
      * lambda e: 1 - risk(e)                -> "most suspicious route"
      * lambda e: -log(p(e))                 -> most probable chain

    Correctness relies on non-negative weights: once a node is popped from
    the heap, its distance is final.

    Time  O((V + E) log V)  (each edge may push one heap entry).
    Space O(V + E) worst case for the heap.
    """
    g.require(source)
    g.require(target)
    dist: dict[Node, float] = {source: 0.0}
    via: dict[Node, tuple[Node, Edge]] = {}
    done: set[Node] = set()
    tie = itertools.count()  # avoids comparing nodes of mixed types in the heap
    heap: list[tuple[float, int, Node]] = [(0.0, next(tie), source)]
    while heap:
        d, _, u = heapq.heappop(heap)
        if u in done:
            continue
        done.add(u)
        if u == target:
            break
        if direction == "out":
            groups = ((v, es) for v, es in g._succ[u].items())
        elif direction == "in":
            groups = ((v, es) for v, es in g._pred[u].items())
        else:
            raise ValueError("direction must be 'out' or 'in'")
        for v, edges in groups:
            if v in done:
                continue
            best_edge = None
            best_w = math.inf
            for e in edges:
                w = weight(e)
                if w < 0:
                    raise ValueError(f"Negative weight on edge {e.edge_id}")
                if w < best_w:
                    best_w, best_edge = w, e
            nd = d + best_w
            if nd < dist.get(v, math.inf):
                dist[v] = nd
                via[v] = (u, best_edge)
                heapq.heappush(heap, (nd, next(tie), v))
    if target not in done:
        return None
    nodes = [target]
    edges: list[Edge] = []
    while nodes[-1] != source:
        prev, e = via[nodes[-1]]
        edges.append(e)
        nodes.append(prev)
    nodes.reverse()
    edges.reverse()
    return WeightedPath(dist[target], nodes, edges)


# ---------------------------------------------------------------------------
# 6. Time-respecting (temporal) paths
# ---------------------------------------------------------------------------


@dataclass
class TemporalPath:
    nodes: list[Node]
    edges: list[Edge]

    @property
    def arrival_time(self) -> float:
        return self.edges[-1].timestamp if self.edges else -math.inf


def earliest_arrival_path(
    g: TransactionGraph,
    source: Node,
    target: Node,
    start_time: float = -math.inf,
) -> Optional[TemporalPath]:
    """Earliest-arriving *time-respecting* path from `source` to `target`.

    Why this matters: plain BFS ignores time, so it can return a "path"
    A -> B -> C where B paid C *before* A paid B. Money cannot flow
    backwards in time. In a time-respecting path each transaction happens
    strictly after the previous one (and the first one at or after
    `start_time`).

    Algorithm (single scan over time-sorted edges):
        arrival[source] = start_time
        for edge (u, v, t) in increasing t:
            if u is reachable and t is after arrival[u] and t < arrival[v]:
                arrival[v] = t;  parent[v] = edge
    Edges are processed in time order, so once arrival[v] is set no later
    edge can improve it. Each node is therefore assigned at most once, and
    the parent pointers form a valid path.

    Note that the earliest-arriving path need not be the one with the
    fewest hops; both are reported by the tracing service.

    Time  O(E log E) to sort the edges + O(E) for the scan.
    Space O(V + E).
    """
    g.require(source)
    g.require(target)
    if source == target:
        return TemporalPath([source], [])
    arrival: dict[Node, float] = {source: start_time}
    parent: dict[Node, Edge] = {}
    for e in sorted(g.edges(), key=lambda x: x.timestamp):
        u, v, t = e.source, e.target, e.timestamp
        if u not in arrival or v == source:
            continue
        ok = t >= start_time if u == source else t > arrival[u]
        if ok and t < arrival.get(v, math.inf):
            arrival[v] = t
            parent[v] = e
    if target not in parent:
        return None
    edges = [parent[target]]
    while edges[-1].source != source:
        edges.append(parent[edges[-1].source])
    edges.reverse()
    return TemporalPath([source] + [e.target for e in edges], edges)


# ---------------------------------------------------------------------------
# 7. Suspicious chains (layering)
# ---------------------------------------------------------------------------


@dataclass
class Chain:
    edges: list[Edge]

    @property
    def nodes(self) -> list[Node]:
        return [self.edges[0].source] + [e.target for e in self.edges]

    @property
    def hops(self) -> int:
        return len(self.edges)


def find_layering_chains(
    g: TransactionGraph,
    min_hops: int = 3,
    max_hops: int = 8,
    amount_tolerance: float = 0.15,
    max_gap: float = 72 * 3600,
    limit: int = 200,
    start_nodes: Optional[Iterable[Node]] = None,
    min_amount: float = 0.0,
    growth_tolerance: Optional[float] = None,
) -> list[Chain]:
    """Find *maximal* transaction chains typical of layering.

    A chain e1, e2, ..., ek qualifies when, for every consecutive pair:
      * e(i+1) starts where e(i) ended (funds are passed on),
      * e(i+1) happens after e(i), within `max_gap` seconds,
      * the amount is at least `min_amount` and lies between
        (1 - amount_tolerance) and (1 + growth_tolerance) times the previous
        hop (pass-through minus a small fee). `growth_tolerance` defaults to
        `amount_tolerance`; investigations use a small value because layered
        funds rarely grow,
    and every account on the chain is distinct, with k >= `min_hops`.

    Only maximal chains are reported (ones that cannot be extended at the
    end, and that start with an edge that does not itself continue an
    earlier qualifying edge), so sub-chains are not listed many times.

    This is a pattern heuristic. It does not determine that fraud happened.

    Time  O(E * b^(d-1)) worst case, bounded by d = max_hops and `limit`.
          In practice the time and amount constraints prune heavily.
    Space O(d) for the current chain, plus the output.
    """
    if min_hops < 1 or max_hops < min_hops:
        raise ValueError("need 1 <= min_hops <= max_hops")

    grow = amount_tolerance if growth_tolerance is None else growth_tolerance

    def continues(prev: Edge, nxt: Edge) -> bool:
        if nxt.source != prev.target or nxt.amount < min_amount:
            return False
        gap = nxt.timestamp - prev.timestamp
        if gap <= 0 or gap > max_gap:
            return False
        if prev.amount <= 0:
            return False
        return (1 - amount_tolerance) * prev.amount <= nxt.amount <= (1 + grow) * prev.amount

    if start_nodes is not None:
        starts = [e for n in start_nodes for e in g.out_edges(n)]
    else:
        starts = list(g.edges())

    results: list[Chain] = []
    for first in starts:
        if first.source == first.target or first.amount < min_amount:
            continue
        # skip edges that are a continuation of some earlier edge (not a chain start)
        if any(continues(p, first) for p in g.in_edges(first.source)):
            continue
        chain = [first]
        on_chain = {first.source, first.target}
        stack = [iter(g.out_edges(first.target))]
        while stack:
            extended = False
            if len(chain) < max_hops:
                for nxt in stack[-1]:
                    if nxt.target in on_chain or not continues(chain[-1], nxt):
                        continue
                    chain.append(nxt)
                    on_chain.add(nxt.target)
                    stack.append(iter(g.out_edges(nxt.target)))
                    extended = True
                    break
            if extended:
                continue
            # cannot extend further from here
            if len(chain) >= min_hops and _is_maximal(g, chain, on_chain, continues, max_hops):
                results.append(Chain(list(chain)))
                if len(results) >= limit:
                    return results
            stack.pop()
            on_chain.discard(chain.pop().target)
    return results


def _is_maximal(g, chain, on_chain, continues, max_hops) -> bool:
    if len(chain) >= max_hops:
        return True
    last = chain[-1]
    return not any(
        e.target not in on_chain and continues(last, e) for e in g.out_edges(last.target)
    )


# ---------------------------------------------------------------------------
# 8. Ego network (used for bounded visualisation)
# ---------------------------------------------------------------------------


def ego_network(
    g: TransactionGraph,
    center: Node,
    depth: int = 2,
    max_nodes: int = 300,
    priority: Optional[Callable[[Node], float]] = None,
) -> set[Node]:
    """Nodes within `depth` undirected hops of `center`, capped at `max_nodes`.

    BFS layer by layer. When a layer would exceed the cap, the nodes with the
    highest `priority` (e.g. risk score) are kept, so the riskiest
    neighbourhood stays visible. This keeps a 200k-node graph renderable in
    the browser.

    Time  O(V' + E' + L log L), where V'/E' is the explored region and L the
          size of the layer that gets truncated.
    Space O(V').
    """
    g.require(center)
    kept: set[Node] = {center}
    frontier = [center]
    for _ in range(depth):
        layer: list[Node] = []
        seen_layer: set[Node] = set()
        for u in frontier:
            for v in g.neighbors(u, "both"):
                if v not in kept and v not in seen_layer:
                    seen_layer.add(v)
                    layer.append(v)
        room = max_nodes - len(kept)
        if room <= 0 or not layer:
            break
        if len(layer) > room:
            if priority is not None:
                layer.sort(key=priority, reverse=True)
            layer = layer[:room]
        kept.update(layer)
        frontier = layer
    return kept


__all__ = [
    "NodeNotFoundError",
    "bfs_reachable",
    "bfs_shortest_path",
    "dfs_preorder",
    "weakly_connected_components",
    "strongly_connected_components",
    "find_cycle",
    "has_cycle",
    "simple_cycles",
    "bounded_simple_cycles",
    "temporal_cycles",
    "dijkstra_path",
    "WeightedPath",
    "earliest_arrival_path",
    "TemporalPath",
    "find_layering_chains",
    "Chain",
    "ego_network",
]
