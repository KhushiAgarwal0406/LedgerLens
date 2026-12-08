"""Time-respecting reachability ("follow the money") - written from scratch.

`earliest_arrival_path` in algorithms.py answers "can money get from A to B,
and when at the earliest?". An investigator usually starts with one account
and asks the open question:

  forward   which accounts could money leaving X (at or after t0) have reached,
            when, and via which chain of transfers?
  backward  which accounts could have funded X (with money arriving by t1),
            and how late could they have sent it?

Both are a single scan over the time-sorted edge list:

  forward   arrival[x] = t0; for (u, v, t) in increasing t:
                if u reached and t > arrival[u] and t < arrival[v]: arrival[v] = t
  backward  departure[x] = t1; for (u, v, t) in decreasing t:
                if v reached and t < departure[v] and t > departure[u]: departure[u] = t

Correctness (forward; backward is the mirror image): edges are processed in
non-decreasing time, so when edge (u, v, t) is examined, arrival[u] already
holds the earliest time u can be reached using edges with time < t. If
arrival[v] is set, it was set by an edge with time <= t and cannot be improved.
Hence each node is assigned exactly once, at its earliest arrival time, and
the parent edges form valid strictly-increasing-time paths.

Time  O(E log E) for the sort + O(E) for the scan.  Space O(V).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from .structures import Edge, Node, TransactionGraph


@dataclass
class Reach:
    time: float          # earliest arrival (forward) or latest departure (backward)
    hops: int
    via: Optional[Edge]  # edge on the path toward / from the root (None for the root)


def _sorted_edges(g: TransactionGraph, reverse: bool) -> list[Edge]:
    return sorted(g.edges(), key=lambda e: e.timestamp, reverse=reverse)


def temporal_reach_forward(
    g: TransactionGraph,
    source: Node,
    start_time: float = -math.inf,
    end_time: float = math.inf,
    max_hops: Optional[int] = None,
) -> dict[Node, Reach]:
    """Earliest time-respecting arrival at every node reachable from `source`.

    The first hop must be at or after `start_time`, later hops strictly after
    the previous one, and every hop at or before `end_time`. With `max_hops`
    set, a node is only expanded if its earliest path has fewer hops (this is
    a heuristic cap for display; the earliest path might be long while a
    later, shorter one exists).
    """
    g.require(source)
    reach: dict[Node, Reach] = {source: Reach(start_time, 0, None)}
    for e in _sorted_edges(g, reverse=False):
        u, v, t = e.source, e.target, e.timestamp
        if t > end_time:
            break
        r = reach.get(u)
        if r is None or v == source or v in reach:
            continue
        if max_hops is not None and r.hops >= max_hops:
            continue
        if (t >= start_time) if u == source else (t > r.time):
            reach[v] = Reach(t, r.hops + 1, e)
    return reach


def temporal_reach_backward(
    g: TransactionGraph,
    target: Node,
    end_time: float = math.inf,
    start_time: float = -math.inf,
    max_hops: Optional[int] = None,
) -> dict[Node, Reach]:
    """Latest departure time from every node that could have funded `target`.

    Mirror of :func:`temporal_reach_forward`: the last hop into `target` must
    be at or before `end_time`, each earlier hop strictly before the next,
    and every hop at or after `start_time`.
    """
    g.require(target)
    reach: dict[Node, Reach] = {target: Reach(end_time, 0, None)}
    for e in _sorted_edges(g, reverse=True):
        u, v, t = e.source, e.target, e.timestamp
        if t < start_time:
            break
        r = reach.get(v)
        if r is None or u == target or u in reach:
            continue
        if max_hops is not None and r.hops >= max_hops:
            continue
        if (t <= end_time) if v == target else (t < r.time):
            reach[u] = Reach(t, r.hops + 1, e)
    return reach


def path_to(reach: dict[Node, Reach], node: Node, forward: bool = True) -> list[Edge]:
    """Edges of the path from the root to `node` (forward) or `node` to the root (backward)."""
    edges: list[Edge] = []
    cur = node
    while (r := reach[cur]).via is not None:
        edges.append(r.via)
        cur = r.via.source if forward else r.via.target
    if forward:
        edges.reverse()
    return edges
