# Graph engine

## Data structure (`app/graph/structures.py`)

`TransactionGraph` is a directed multigraph:

```
_succ[u][v] -> [Edge, ...]   all transactions u -> v
_pred[v][u] -> [Edge, ...]   reverse index (same Edge objects)
```

* Parallel edges are kept: two accounts can transact many times, with different amounts and times.
* Insertion-ordered dicts make every traversal deterministic (and comparable with NetworkX order).
* Duplicate transaction ids raise `DuplicateEdgeError`; unknown nodes raise `NodeNotFoundError`.
* `add_edge` is O(1) amortised; memory O(V + E).

## Algorithms (`app/graph/algorithms.py`)

| Function | Idea | Time | Space |
|---|---|---|---|
| `bfs_reachable` | FIFO layers; first discovery = min hops | O(V+E) | O(V) |
| `bfs_shortest_path` | BFS + parent pointers, early exit | O(V+E) | O(V) |
| `dfs_preorder` | explicit stack of neighbour iterators (same order as recursive DFS) | O(V+E) | O(V) |
| `weakly_connected_components` | BFS over in+out neighbours from each unseen node | O(V+E) | O(V) |
| `strongly_connected_components` | Tarjan: index + low-link, iterative | O(V+E) | O(V) |
| `find_cycle` / `has_cycle` | three-colour DFS; edge to GREY node = back edge | O(V+E) | O(V) |
| `bounded_simple_cycles` | SCC filter, then depth-bounded DFS rooted at smallest node (global) or at focus nodes (focused); expansion budget | O(V+E) + O(S·b^(k-1)) | O(k) |
| `temporal_cycles` | DFS over *edges*, each hop later than the previous, within a window | O(D·b_t^(k-1)) | O(k) |
| `dijkstra_path` | binary heap, lazy deletion, cheapest parallel edge per hop | O((V+E) log V) | O(V+E) |
| `earliest_arrival_path` | one scan over time-sorted edges | O(E log E) | O(V+E) |
| `find_layering_chains` | DFS over edges with time-gap and amount-ratio pruning, maximal chains only | O(E·b^(d-1)) bounded | O(d) |
| `ego_network` | BFS layers, truncated by risk priority | O(V'+E'+L log L) | O(V') |
| `tracing.temporal_reach_forward` | one scan over time-sorted edges; first qualifying edge sets earliest arrival | O(E log E) | O(V) |
| `tracing.temporal_reach_backward` | mirror image: scan in decreasing time, latest departure | O(E log E) | O(V) |
| `tracing.path_to` | follow parent edges back to the root | O(path length) | O(path length) |

Symbols: V nodes, E edges, b branching factor, k/d depth bound, S start nodes, D out-degree of the
queried node, b_t out-edges inside the time window, L truncated layer size.

### Design notes

* **Iterative everywhere.** CPython's default recursion limit (~1000) is shorter than real payment chains;
  a test runs DFS/BFS over a 5,000-hop chain.
* **Why Tarjan for cycles.** Every directed cycle lives inside one SCC, so SCCs prune the search space
  before the exponential part starts.
* **Why the focused + temporal variants exist.** In the synthetic graph every account (1,620 of 1,620) falls in one SCC; full
  structural enumeration did not finish. An investigator asks about *one* account, and real round-tripping is
  time-ordered; both constraints make the problem tractable.
* **Earliest-arrival correctness.** Edges are scanned in increasing time; a node's arrival time can only
  be set by the first qualifying edge, so it is assigned at most once and parent pointers form a valid
  path. Hops must be *strictly* later than the previous one, which makes ties unambiguous.
* **Dijkstra weights** must be non-negative (checked). Unit weights reproduce BFS (tested).

## Testing strategy (`tests/unit/test_graph_algorithms.py`)

* 25 seeded random multigraphs with self-loops and parallel edges per property.
* NetworkX oracle: reachability, shortest-path lengths, DFS order, WCC, SCC, DAG check, bounded simple
  cycles (global and focused), Dijkstra lengths.
* Brute-force oracle where NetworkX has no equivalent: earliest-arrival paths, temporal cycles.
* Edge cases: missing nodes, disconnected graphs, empty graph, duplicate transactions, parallel edges,
  self-loops, deep chains, negative weights, truncation flag.
* Planted-pattern recovery on synthetic data (`test_synthetic_generator.py`).

## Time-respecting reachability (`app/graph/tracing.py`)

`earliest_arrival_path` answers a two-point question. Investigators usually start from one account and
ask the open question: *where could this money have gone* (forward), or *who could have funded this
account* (backward), respecting time. Both are answered by one scan:

```
forward:  arrival[x] = t0
          for (u, v, t) in edges sorted by t ascending:
              if u reached and t > arrival[u] and v not reached: arrival[v] = t, parent[v] = edge
backward: departure[x] = t1
          for (u, v, t) in edges sorted by t descending:
              if v reached and t < departure[v] and u not reached: departure[u] = t, child[u] = edge
```

**Correctness.** Edges are visited in non-decreasing time. When `(u, v, t)` is examined, `arrival[u]`
already holds the earliest time `u` can be reached using edges earlier than `t`; if `v` was already
reached it was by an edge with time ≤ `t`, which cannot be improved. Each node is therefore assigned once,
at its true earliest arrival, and parent edges form strictly time-increasing paths. Ties are safe because
hops must be strictly later than the previous one. The backward scan is the same argument with time reversed.

**Tests** (`tests/unit/test_tracing.py`, 83 tests): agreement with a brute-force enumeration of every
time-respecting walk on 25 random multigraphs with deliberate timestamp ties (both directions, with and
without time windows); agreement with `earliest_arrival_path` for every target; valid, strictly increasing
reconstructed paths; the A→B (t=5), B→C (t=1) counter-example where BFS reaches C and money cannot;
`max_hops`; a 5,000-hop chain (no recursion).

## Where each algorithm is used in the application

| Algorithm | Endpoint | UI |
|---|---|---|
| `bfs_reachable` | `/graph/network`, `/graph/trace` (static comparison) | Network explorer, Tracing ("reachable ignoring time") |
| `bfs_shortest_path` | `/graph/paths` → `fewest_hops` | Tracing → Route between two |
| `dfs_preorder` | `/graph/trace` → `dfs_preview` | branch exploration preview |
| `weakly_connected_components` | `/graph/stats`, `/graph/components?kind=weak` | Network explorer → Clusters |
| `strongly_connected_components` | `/graph/stats`, `/graph/components?kind=strong` | Network explorer → Clusters |
| `find_cycle` | `/graph/stats`, per-component `has_cycle` | structure panel, cluster cards |
| `bounded_simple_cycles` | `/graph/cycles?mode=structural` | API (loops ignoring time) |
| `temporal_cycles` | `/graph/cycles?mode=temporal` | Network explorer → Loops |
| `dijkstra_path` | `/graph/paths` → `most_suspicious` (w = 1 − risk + 0.05) | Tracing → Route between two |
| `earliest_arrival_path` | `/graph/paths` → `earliest_arrival` | Tracing → Route between two |
| `find_layering_chains` | `/graph/chains` | Network explorer → Chains |
| `ego_network` | `/graph/network` (risk-prioritised truncation) | Network explorer, account page |
| `temporal_reach_forward/backward` | `/graph/trace` | Tracing → Follow the money |

### Measured on the synthetic graph (1,620 nodes, 53,316 edges, one laptop-class core)

| Operation | Time |
|---|---|
| WCC / Tarjan SCC over the full graph | ≈ 11 ms each |
| Temporal reach (forward, all edges sorted) | ≈ 9–16 ms |
| Temporal cycles through one account (≤ 6 hops, 21-day window) | ≈ 10 ms |
| Global layering-chain search (limit 100) | ≈ 0.7 s |
| Building the in-memory graph from PostgreSQL | ≈ 0.5 s, once per process |

The API returns the measured time with each analysis so it can be shown in the UI.
