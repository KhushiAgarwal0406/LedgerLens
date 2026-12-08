"""Graph / tracing API integration: results must satisfy the definitions of each
algorithm on the real loaded data."""

from __future__ import annotations

from tests.integration.conftest import ok


def _first(patterns, kind):
    return next(p for p in patterns if p["pattern_type"] == kind)


def test_network_ego_graph(client, patterns):
    center = _first(patterns, "fan_in")["accounts"][0]
    n = ok(client.get(f"/api/graph/network?center={center}&depth=2&max_nodes=40"))
    ids = {x["id"] for x in n["nodes"]}
    assert center in ids and len(ids) <= 40
    assert n["nodes"][0]["id"] == center and n["nodes"][0]["is_center"]
    for e in n["edges"]:
        assert e["source"] in ids and e["target"] in ids and e["count"] >= 1
        assert 0 <= e["max_risk"] <= 1 and e["first_time"] <= e["last_time"]
    assert n["total_reachable"] >= len(ids)
    d1 = ok(client.get(f"/api/graph/network?center={center}&depth=1&max_nodes=400"))
    assert not d1["truncated"]
    assert client.get("/api/graph/network?center=NOPE").status_code == 404
    assert client.get(f"/api/graph/network?center={center}&depth=9").status_code == 422


def test_subgraph_and_stats(client, patterns, env):
    nodes = _first(patterns, "cycle")["accounts"]
    s = ok(client.post("/api/graph/subgraph", json={"nodes": nodes}))
    assert {x["id"] for x in s["nodes"]} == set(nodes)
    assert len(s["edges"]) >= len(nodes)  # the planted loop is inside
    assert client.post("/api/graph/subgraph", json={"nodes": ["NOPE"]}).status_code == 404
    st = ok(client.get("/api/graph/stats"))
    assert st["nodes"] == len(env["dataset"].accounts) and st["has_cycle"] and st["scc"]["largest"] >= 2
    assert sum(st["wcc"]["sizes"]) <= st["nodes"]


def test_components_on_flagged_subgraph(client):
    c = ok(client.get("/api/graph/components?scope=flagged&kind=weak&min_size=2"))
    assert c["graph_edges"] > 0 and c["components"]
    sizes = [x["size"] for x in c["components"]]
    assert sizes == sorted(sizes, reverse=True)
    for comp in c["components"]:
        assert comp["size"] >= 2 and len(comp["nodes"]) == min(comp["size"], 400)
    s = ok(client.get("/api/graph/components?scope=flagged&kind=strong&min_size=2"))
    assert all(x["has_cycle"] for x in s["components"])  # every non-trivial SCC contains a cycle


def test_temporal_cycles_are_round_trips_in_time(client, patterns):
    p = _first(patterns, "cycle")
    node = p["accounts"][0]
    res = ok(client.get(f"/api/graph/cycles?node={node}&mode=temporal&max_length=6&window_days=14"))
    assert res["cycles"], "planted cycle must be recovered"
    planted = set(p["tx_ids"])
    assert any({h["tx_id"] for h in c["hops"]} <= planted for c in res["cycles"])
    for c in res["cycles"]:
        hops = c["hops"]
        assert c["nodes"][0] == c["nodes"][-1] == node
        assert all(a["target"] == b["source"] for a, b in zip(hops, hops[1:]))
        assert all(a["timestamp"] < b["timestamp"] for a, b in zip(hops, hops[1:]))
        assert c["duration"] <= 14 * 86400


def test_structural_cycles(client, patterns):
    node = _first(patterns, "cycle")["accounts"][0]
    res = ok(client.get(f"/api/graph/cycles?node={node}&mode=structural&max_length=4&limit=20"))
    for c in res["cycles"]:
        assert node in c["nodes"] and c["nodes"][0] == c["nodes"][-1]
        assert len(c["nodes"]) - 1 <= 4
        assert len(set(c["nodes"][:-1])) == len(c["nodes"]) - 1  # simple


def test_layering_chains(client, patterns):
    p = _first(patterns, "layering")
    res = ok(client.get(f"/api/graph/chains?node={p['accounts'][0]}&min_hops=3"))
    assert res["chains"]
    assert any({h["tx_id"] for h in c["hops"]} == set(p["tx_ids"]) for c in res["chains"])
    for c in res["chains"]:
        hops = c["hops"]
        assert c["length"] >= 3 and len(set(c["nodes"])) == len(c["nodes"])
        for a, b in zip(hops, hops[1:]):
            assert a["target"] == b["source"] and a["timestamp"] < b["timestamp"]
            assert b["timestamp"] - a["timestamp"] <= 72 * 3600
            assert 0.85 * a["amount"] <= b["amount"] <= 1.02 * a["amount"]
    glob = ok(client.get("/api/graph/chains?limit=100"))
    assert sum(1 for c in glob["chains"] if c["illicit_hops"] == c["length"]) >= 4
    assert client.get("/api/graph/chains?min_hops=6&max_hops=3").status_code == 422


def test_three_paths(client, patterns):
    p = _first(patterns, "layering")
    src, dst = p["accounts"][0], p["accounts"][-1]
    res = ok(client.get(f"/api/graph/paths?source={src}&target={dst}"))
    fh, ea, ms = res["fewest_hops"], res["earliest_arrival"], res["most_suspicious"]
    assert fh and ea and ms
    for path in (fh, ea, ms):
        assert path["nodes"][0] == src and path["nodes"][-1] == dst
        assert all(a["target"] == b["source"] for a, b in zip(path["hops"], path["hops"][1:]))
    assert fh["length"] <= ea["length"] and fh["length"] <= ms["length"]
    assert ea["time_respecting"]
    assert client.get(f"/api/graph/paths?source={src}&target={src}").status_code == 422
    assert client.get(f"/api/graph/paths?source={src}&target={dst}&start=notadate").status_code == 422


def test_trace_forward_and_backward(client, patterns):
    src = _first(patterns, "layering")["accounts"][0]
    f = ok(client.get(f"/api/graph/trace?node={src}&direction=forward&max_hops=3&limit=300"))
    assert f["temporal_reach"] <= f["static_reach"]  # time can only remove routes
    for it in f["items"]:
        hops = it["path"]
        assert hops[0]["source"] == src and hops[-1]["target"] == it["node"]
        assert len(hops) == it["hops"] <= 3
        assert all(a["timestamp"] < b["timestamp"] for a, b in zip(hops, hops[1:]))
        assert it["time"] == hops[-1]["timestamp"]
    ids = {n["id"] for n in f["tree"]["nodes"]}
    assert src in ids and all(e["source"] in ids and e["target"] in ids for e in f["tree"]["edges"])
    dst = _first(patterns, "fan_in")["accounts"][-1]
    b = ok(client.get(f"/api/graph/trace?node={dst}&direction=backward&max_hops=2"))
    for it in b["items"]:
        hops = it["path"]
        assert hops[0]["source"] == it["node"] and hops[-1]["target"] == dst
        assert all(a["timestamp"] < b_["timestamp"] for a, b_ in zip(hops, hops[1:]))
