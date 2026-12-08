"""Feature leakage, Elliptic schema validation, and training-protocol tests."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from app.ml import elliptic
from app.ml.evaluate import best_f1_threshold, classification_report
from app.ml.features import FEATURE_NAMES, build_features
from app.ml.train import Split, train_and_evaluate

T0 = pd.Timestamp("2025-01-01T00:00:00Z")


def frame(rows):
    tx = pd.DataFrame(rows, columns=["tx_id", "sender", "receiver", "amount", "timestamp", "tx_type"])
    tx["timestamp"] = pd.to_datetime(tx["timestamp"], utc=True)
    return tx


ACC = pd.DataFrame({"account_id": list("ABCDE"), "opened_at": pd.to_datetime(["2024-01-01T00:00:00Z"] * 5, utc=True)})


# ------------------------------------------------------------------ features
def test_features_use_only_past_transactions():
    base = [
        ("1", "A", "B", 100.0, T0, "transfer"),
        ("2", "B", "C", 95.0, T0 + pd.Timedelta(minutes=10), "transfer"),
    ]
    future = [("3", "B", "D", 5000.0, T0 + pd.Timedelta(hours=1), "transfer")]
    f1 = build_features(frame(base), ACC)
    f2 = build_features(frame(base + future), ACC)
    # adding a later transaction must not change features of earlier ones
    pd.testing.assert_frame_equal(f1, f2.iloc[:2])


def test_same_timestamp_transactions_do_not_see_each_other():
    rows = [("1", "A", "B", 100.0, T0, "transfer"), ("2", "A", "C", 100.0, T0, "transfer")]
    f = build_features(frame(rows), ACC)
    assert (f["sender_out_count_24h"] == 0).all()


def test_passthrough_and_reverse_features():
    rows = [
        ("1", "A", "B", 1000.0, T0, "transfer"),
        ("2", "B", "C", 980.0, T0 + pd.Timedelta(minutes=5), "transfer"),
        ("3", "C", "B", 10.0, T0 + pd.Timedelta(hours=2), "transfer"),
    ]
    f = build_features(frame(rows), ACC)
    assert f.loc[1, "passthrough_ratio"] == pytest.approx(0.98)
    assert f.loc[1, "hours_since_sender_inflow"] == pytest.approx(5 / 60)
    assert f.loc[2, "reverse_pair_recent"] == 1.0
    assert f.loc[0, "hours_since_sender_inflow"] == 168.0  # capped, no inflow seen


def test_window_expires_after_24h():
    rows = [("1", "A", "B", 10.0, T0, "transfer"), ("2", "A", "C", 10.0, T0 + pd.Timedelta(hours=25), "transfer")]
    f = build_features(frame(rows), ACC)
    assert f.loc[1, "sender_out_count_24h"] == 0
    assert f.loc[1, "sender_history_log"] > 0  # lifetime history still counts


def test_unsorted_input_gives_same_features():
    rows = [("1", "A", "B", 10.0, T0, "transfer"), ("2", "B", "C", 9.0, T0 + pd.Timedelta(hours=1), "transfer")]
    a, b = frame(rows), frame(rows[::-1])
    f_sorted = build_features(a, ACC).set_index(a["tx_id"])
    f_rev = build_features(b, ACC).set_index(b["tx_id"])
    pd.testing.assert_frame_equal(f_sorted, f_rev.loc[f_sorted.index])


def test_empty_dataset():
    f = build_features(frame([]), ACC)
    assert list(f.columns) == FEATURE_NAMES and len(f) == 0


# ----------------------------------------------------------- elliptic schema
def write_fake_elliptic(d, n=60, extra_col=False, bad_class=False, dangling_edge=False):
    """Tiny files in the Elliptic *format* (random values, not real data)."""
    rng = np.random.default_rng(0)
    ids = np.arange(1000, 1000 + n)
    steps = np.repeat(np.arange(1, 4), n // 3)
    feats = np.column_stack([ids, steps, rng.normal(size=(n, 165 + (1 if extra_col else 0)))])
    df = pd.DataFrame(feats)
    df[0] = df[0].astype(int)
    df[1] = df[1].astype(int)
    df.to_csv(d / elliptic.FEATURES_FILE, header=False, index=False)
    cls = np.array(["1", "2", "unknown"] * (n // 3))
    if bad_class:
        cls[0] = "3"
    pd.DataFrame({"txId": ids, "class": cls}).to_csv(d / elliptic.CLASSES_FILE, index=False)
    edges = pd.DataFrame({"txId1": ids[:-1], "txId2": ids[1:]})
    if dangling_edge:
        edges.loc[0, "txId2"] = 99999
    edges = pd.concat([edges, edges.iloc[:2]])  # include duplicate edges
    edges.to_csv(d / elliptic.EDGES_FILE, index=False)


def test_elliptic_load_and_labels(tmp_path):
    write_fake_elliptic(tmp_path)
    data = elliptic.load(tmp_path)
    s = data.summary()
    assert s == {"nodes": 60, "edges": 59, "time_steps": 3, "illicit": 20, "licit": 20,
                 "unknown": 20, "features": 165}
    assert set(data.nodes["label"]) == {1, 0, -1}
    assert len(data.labelled) == 40  # unknown excluded, never mapped to licit
    assert data.nodes.columns[:3].tolist() == ["txId", "time_step", "label"]


@pytest.mark.parametrize("kw,msg", [
    ({"extra_col": True}, "columns"),
    ({"bad_class": True}, "Unexpected class"),
    ({"dangling_edge": True}, "Edge list"),
])
def test_elliptic_schema_errors(tmp_path, kw, msg):
    write_fake_elliptic(tmp_path, **kw)
    with pytest.raises(elliptic.SchemaError, match=msg):
        elliptic.load(tmp_path)


def test_elliptic_missing_files(tmp_path):
    with pytest.raises(FileNotFoundError):
        elliptic.load(tmp_path)


def test_find_dataset_dir(tmp_path):
    nested = tmp_path / "Downloads" / "elliptic_bitcoin_dataset"
    nested.mkdir(parents=True)
    write_fake_elliptic(nested)
    assert elliptic.find_dataset_dir([tmp_path / "nope", tmp_path]) == nested


# ------------------------------------------------------------------ training
def make_data(n=3000, seed=0, pos_rate=0.05):
    rng = np.random.default_rng(seed)
    steps = np.sort(rng.integers(1, 31, size=n))
    y = (rng.random(n) < pos_rate).astype(int)
    X = pd.DataFrame({"signal": y * 1.5 + rng.normal(size=n), "noise": rng.normal(size=n)})
    return X, y, steps


def test_split_must_be_chronological():
    with pytest.raises(ValueError):
        Split(train=(1, 20), val=(15, 25), test=(26, 30)).validate()


def test_training_protocol_and_real_metrics(tmp_path):
    X, y, steps = make_data()
    y_unknown = y.copy()
    y_unknown[:200] = -1  # unknown labels must be dropped
    split = Split((1, 20), (21, 25), (26, 30))
    res = train_and_evaluate(X, y_unknown, steps, split, "unit", "synthetic", out_dir=tmp_path,
                             algorithms=["logistic_regression", "random_forest", "xgboost"])
    lr = res.models["logistic_regression"]
    known = y_unknown >= 0
    assert sum(v["n"] for v in lr["split_sizes"].values()) == known.sum()
    # metrics really come from the model: recompute test F1 from saved model
    import joblib
    model = joblib.load(tmp_path / "unit" / "logistic_regression" / "model.joblib")
    m = (steps >= 26) & known
    p = model.predict_proba(X[m])[:, 1]
    rep = classification_report(y[m], p, lr["decision_threshold"])
    assert rep["f1"] == pytest.approx(lr["test"]["f1"])
    assert lr["test"]["roc_auc"] > 0.7  # signal is learnable
    assert (tmp_path / "unit" / "summary.json").exists()
    try:
        import xgboost  # noqa: F401
    except ImportError:
        assert "xgboost" in res.skipped  # recorded, never silently replaced


def test_split_without_positives_fails_loudly():
    X, y, steps = make_data()
    y[steps >= 26] = 0
    with pytest.raises(ValueError, match="no positive"):
        train_and_evaluate(X, y, steps, Split((1, 20), (21, 25), (26, 30)), "u", "synthetic",
                           algorithms=["logistic_regression"])


def test_threshold_and_report_basics():
    y = np.array([0, 0, 1, 1, 0, 1])
    p = np.array([0.1, 0.4, 0.35, 0.8, 0.2, 0.9])
    thr = best_f1_threshold(y, p)
    rep = classification_report(y, p, thr)
    cm = rep["confusion_matrix"]
    assert cm["tp"] + cm["fn"] == 3 and cm["tn"] + cm["fp"] == 3
    # one licit item (0.4) outranks an illicit one (0.35): best F1 is 6/7 at threshold 0.35
    assert thr == pytest.approx(0.35)
    assert rep["f1"] == pytest.approx(6 / 7)
    with pytest.raises(ValueError):
        best_f1_threshold(np.zeros(4), np.ones(4))


def test_elliptic_training_script_end_to_end(tmp_path):
    """Runs the real training entry point on a format-only fixture spanning 49 steps."""
    from scripts.train_elliptic import run

    rng = np.random.default_rng(1)
    n = 49 * 20
    ids = np.arange(1, n + 1)
    steps = np.repeat(np.arange(1, 50), 20)
    labels = rng.choice(["1", "2", "unknown"], size=n, p=[0.15, 0.45, 0.40])
    X = rng.normal(size=(n, 165))
    X[:, 0] += (labels == "1") * 2.0
    df = pd.DataFrame(np.column_stack([ids, steps, X]))
    df[0], df[1] = df[0].astype(int), df[1].astype(int)
    raw = tmp_path / "raw"
    raw.mkdir()
    df.to_csv(raw / elliptic.FEATURES_FILE, header=False, index=False)
    pd.DataFrame({"txId": ids, "class": labels}).to_csv(raw / elliptic.CLASSES_FILE, index=False)
    pd.DataFrame({"txId1": ids[:-1], "txId2": ids[1:]}).to_csv(raw / elliptic.EDGES_FILE, index=False)
    res = run(raw, tmp_path / "out", "local", algorithms=["logistic_regression"])
    info = res.models["logistic_regression"]
    assert info["dataset_kind"] == "elliptic" and info["split"]["test"] == [35, 49]
    assert info["data_summary"]["unknown"] == int((labels == "unknown").sum())
    assert sum(v["n"] for v in info["split_sizes"].values()) == int((labels != "unknown").sum())
    assert len(info["feature_names"]) == 93 and "time_step" not in info["feature_names"]
