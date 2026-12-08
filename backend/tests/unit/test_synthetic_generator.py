"""The synthetic dataset is deterministic, internally consistent, and its planted
patterns can be recovered by the graph algorithms."""

from __future__ import annotations

import json

import pandas as pd
import pytest

from app.data.synthetic_generator import DISCLAIMER, SyntheticConfig, generate
from app.graph import algorithms as alg
from app.graph.builder import account_graph_from_frame

SMALL = SyntheticConfig(seed=7, n_accounts=400, days=60, n_fan_in=5, n_fan_out=5,
                        n_cycles=8, n_layering=8, n_pass_through=5, n_mule_accounts=60)


@pytest.fixture(scope="module")
def ds():
    return generate(SMALL)


@pytest.fixture(scope="module")
def graph(ds):
    return account_graph_from_frame(ds.transactions, ds.accounts)


def test_deterministic_for_same_seed(ds):
    again = generate(SMALL)
    pd.testing.assert_frame_equal(ds.transactions, again.transactions)
    pd.testing.assert_frame_equal(ds.accounts, again.accounts)


def test_different_seed_differs(ds):
    other = generate(SyntheticConfig(**{**SMALL.__dict__, "seed": 8}))
    assert not ds.transactions["amount"].equals(other.transactions["amount"])


def test_schema_and_integrity(ds):
    tx, acc = ds.transactions, ds.accounts
    assert tx["tx_id"].is_unique and acc["account_id"].is_unique
    assert set(tx["sender"]) | set(tx["receiver"]) <= set(acc["account_id"])
    assert (tx["sender"] != tx["receiver"]).all()
    assert (tx["amount"] > 0).all()
    assert tx["timestamp"].is_monotonic_increasing
    assert set(tx["label"]) == {"licit", "illicit"}
    assert tx["time_step"].between(1, SMALL.days).all()
    # pattern columns are filled exactly for illicit rows
    assert (tx["pattern_id"].notna() == (tx["label"] == "illicit")).all()


def test_no_transaction_before_account_opened(ds):
    opened = ds.accounts.set_index("account_id")["opened_at"]
    tx = ds.transactions
    for col in ("sender", "receiver"):
        assert (tx["timestamp"] >= tx[col].map(opened)).all(), col


def test_class_imbalance_is_realistic(ds):
    rate = (ds.transactions["label"] == "illicit").mean()
    assert 0.005 < rate < 0.06


def test_patterns_reference_real_transactions(ds):
    ids = set(ds.transactions["tx_id"])
    for p in ds.patterns:
        assert p.tx_ids and set(p.tx_ids) <= ids
    types = {p.pattern_type for p in ds.patterns}
    assert types == {"fan_in", "fan_out", "cycle", "layering", "pass_through"}


def test_planted_cycles_are_found(ds, graph):
    for p in (p for p in ds.patterns if p.pattern_type == "cycle"):
        found = alg.temporal_cycles(graph, p.accounts[0], max_length=len(p.accounts), limit=10_000)
        assert sorted(p.tx_ids) in [sorted(e.edge_id for e in c) for c in found], p.pattern_id


def test_planted_layering_chains_are_found(ds, graph):
    tx = ds.transactions.set_index("tx_id")
    for p in (p for p in ds.patterns if p.pattern_type == "layering"):
        chains = alg.find_layering_chains(graph, min_hops=3, start_nodes=[p.accounts[0]])
        planted = list(tx.loc[p.tx_ids].sort_values("timestamp").index)
        assert any(
            [e.edge_id for e in c.edges][: len(planted)] == planted for c in chains
        ), p.pattern_id


def test_planted_chain_is_time_respecting(ds, graph):
    p = next(p for p in ds.patterns if p.pattern_type == "layering")
    path = alg.earliest_arrival_path(graph, p.accounts[0], p.accounts[-1])
    assert path is not None


def test_save_writes_disclaimer(ds, tmp_path):
    out = ds.save(tmp_path / "syn")
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["kind"] == "synthetic" and manifest["disclaimer"] == DISCLAIMER
    assert manifest["counts"]["transactions"] == len(ds.transactions)
    assert (out / "transactions.csv").exists() and (out / "patterns.json").exists()
