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
