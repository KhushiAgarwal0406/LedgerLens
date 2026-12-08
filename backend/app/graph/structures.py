"""Directed multigraph used by every graph algorithm in LedgerLens.

Why a custom structure instead of using NetworkX directly?
    The project's graph algorithms are implemented from scratch, so they need
    a small, explicit data structure whose costs are easy to reason about.
    NetworkX is used only in the test suite, as an independent reference.

Representation
    Adjacency lists stored as nested dictionaries:

        _succ[u][v] -> list[Edge]   (all transactions u -> v)
        _pred[v][u] -> list[Edge]   (same Edge objects, reverse index)

    * Parallel edges are allowed: two accounts can transact many times.
    * Python dicts preserve insertion order, so traversals are deterministic.

Costs (V = nodes, E = edges)
    add_node / add_edge        O(1) amortised
    successors / predecessors  O(out-degree) / O(in-degree) to iterate
    memory                     O(V + E)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Hashable, Iterable, Iterator

Node = Hashable


class GraphError(Exception):
    """Base error for graph operations."""


class NodeNotFoundError(GraphError, KeyError):
    """Raised when an algorithm is asked about a node that does not exist."""

    def __init__(self, node: Node) -> None:
        super().__init__(f"Node not found: {node!r}")
        self.node = node


class DuplicateEdgeError(GraphError, ValueError):
    """Raised when an edge id is inserted twice (duplicate transaction)."""


@dataclass(frozen=True, slots=True)
class Edge:
    """A single directed transaction between two nodes."""

    edge_id: str
    source: Node
    target: Node
    amount: float = 0.0
    timestamp: float = 0.0  # seconds since epoch (or a time step for Elliptic)
    attrs: dict[str, Any] = field(default_factory=dict, compare=False, hash=False)


class TransactionGraph:
    """Directed multigraph with forward and reverse adjacency indexes."""

    def __init__(self) -> None:
        self._succ: dict[Node, dict[Node, list[Edge]]] = {}
        self._pred: dict[Node, dict[Node, list[Edge]]] = {}
        self._node_attrs: dict[Node, dict[str, Any]] = {}
        self._edges: dict[str, Edge] = {}

    # ------------------------------------------------------------------ build
    def add_node(self, node: Node, **attrs: Any) -> None:
        if node not in self._succ:
            self._succ[node] = {}
            self._pred[node] = {}
            self._node_attrs[node] = {}
        self._node_attrs[node].update(attrs)

    def add_edge(
        self,
        edge_id: str,
        source: Node,
        target: Node,
        amount: float = 0.0,
        timestamp: float = 0.0,
        **attrs: Any,
    ) -> Edge:
        if edge_id in self._edges:
            raise DuplicateEdgeError(f"Duplicate edge id: {edge_id!r}")
        self.add_node(source)
        self.add_node(target)
        edge = Edge(edge_id, source, target, float(amount), float(timestamp), dict(attrs))
        self._succ[source].setdefault(target, []).append(edge)
        self._pred[target].setdefault(source, []).append(edge)
        self._edges[edge_id] = edge
        return edge

    # ---------------------------------------------------------------- queries
    def has_node(self, node: Node) -> bool:
        return node in self._succ

    def require(self, node: Node) -> None:
        if node not in self._succ:
            raise NodeNotFoundError(node)

    def nodes(self) -> list[Node]:
        return list(self._succ)

    def node_attrs(self, node: Node) -> dict[str, Any]:
        self.require(node)
        return self._node_attrs[node]

    def number_of_nodes(self) -> int:
        return len(self._succ)

    def number_of_edges(self) -> int:
        return len(self._edges)

    def edge(self, edge_id: str) -> Edge:
        return self._edges[edge_id]

    def edges(self) -> Iterator[Edge]:
        return iter(self._edges.values())

    def successors(self, node: Node) -> Iterable[Node]:
        self.require(node)
        return self._succ[node].keys()

    def predecessors(self, node: Node) -> Iterable[Node]:
        self.require(node)
        return self._pred[node].keys()

    def neighbors(self, node: Node, direction: str = "out") -> Iterable[Node]:
        """Distinct neighbours. direction: 'out', 'in' or 'both'."""
        if direction == "out":
            return self.successors(node)
        if direction == "in":
            return self.predecessors(node)
        if direction == "both":
            self.require(node)
            # dict union keeps first-seen order and removes duplicates
            return (self._succ[node] | self._pred[node]).keys()
        raise ValueError(f"direction must be 'out', 'in' or 'both', got {direction!r}")

    def out_edges(self, node: Node) -> list[Edge]:
        self.require(node)
        return [e for edges in self._succ[node].values() for e in edges]

    def in_edges(self, node: Node) -> list[Edge]:
        self.require(node)
        return [e for edges in self._pred[node].values() for e in edges]

    def edges_between(self, source: Node, target: Node) -> list[Edge]:
        self.require(source)
        return list(self._succ[source].get(target, []))

    def out_degree(self, node: Node) -> int:
        return len(self.out_edges(node))

    def in_degree(self, node: Node) -> int:
        return len(self.in_edges(node))

    def subgraph(self, nodes: Iterable[Node]) -> "TransactionGraph":
        """Induced subgraph on `nodes`. O(sum of out-degrees of `nodes`)."""
        keep = set(nodes)
        sub = TransactionGraph()
        for n in self._succ:  # preserve original order
            if n in keep:
                sub.add_node(n, **self._node_attrs[n])
        for n in sub.nodes():
            for v, edges in self._succ[n].items():
                if v in keep:
                    for e in edges:
                        sub.add_edge(e.edge_id, e.source, e.target, e.amount, e.timestamp, **e.attrs)
        return sub

    @classmethod
    def from_edges(cls, edges: Iterable[tuple], nodes: Iterable[Node] = ()) -> "TransactionGraph":
        """Build from (edge_id, source, target[, amount[, timestamp]]) tuples."""
        g = cls()
        for n in nodes:
            g.add_node(n)
        for item in edges:
            g.add_edge(*item)
        return g

    def __contains__(self, node: object) -> bool:
        return node in self._succ

    def __len__(self) -> int:
        return len(self._succ)
