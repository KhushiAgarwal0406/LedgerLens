"""Regression tests: the synthetic benchmark must not be artificially easy.

The first generator version leaked the label through shortcuts. Mule accounts
were brand new and did nothing except launder, and illicit amounts sat far
above ordinary payments, so a random forest reached F1 of about 0.98 using
mostly account age and amount. These tests keep those shortcuts closed.

They check the *data*, not a target score. The single model-level test
only guards against near-perfect separation coming back.
"""

from __future__ import annotations

import numpy as np
import pytest
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import average_precision_score, roc_auc_score

from app.data.synthetic_generator import SyntheticConfig, generate
from app.ml.features import build_features


@pytest.fixture(scope="module")
def data():
    ds = generate(SyntheticConfig(seed=42))
    X = build_features(ds.transactions, ds.accounts)
    y = (ds.transactions["label"] == "illicit").astype(int).to_numpy()
    return ds, X, y


def univariate_auc(x, y) -> float:
    a = roc_auc_score(y, x)
    return max(a, 1 - a)


def test_account_age_alone_is_weak(data):
    _, X, y = data
    assert univariate_auc(X["sender_account_age_days"], y) < 0.65
    assert univariate_auc(X["receiver_account_age_days"], y) < 0.65


def test_amount_alone_does_not_separate_classes(data):
    _, X, y = data
    assert univariate_auc(X["log_amount"], y) < 0.88


def test_no_single_feature_is_near_perfect(data):
    _, X, y = data
    worst = max(univariate_auc(X[c], y) for c in X.columns if X[c].nunique() > 1)
    assert worst < 0.9


def test_mule_accounts_have_ordinary_activity(data):
    ds, _, _ = data
    tx = ds.transactions
    mules = set(ds.accounts.loc[ds.accounts["is_mule"], "account_id"])
    licit = tx[tx["label"] == "licit"]
    active = mules & (set(licit["sender"]) | set(licit["receiver"]))
    assert len(active) / len(mules) > 0.8


def test_patterns_also_use_established_accounts(data):
    ds, _, _ = data
    mules = set(ds.accounts.loc[ds.accounts["is_mule"], "account_id"])
    members = {a for p in ds.patterns for a in p.accounts}
    assert len(members - mules) / len(members) > 0.3


def test_illicit_amounts_overlap_ordinary_transfers(data):
    ds, _, _ = data
    tx = ds.transactions
    legit = tx.loc[(tx["label"] == "licit") & (tx["tx_type"] != "merchant_payment"), "amount"]
    lo, hi = np.percentile(legit, [5, 99.5])
    illicit = tx.loc[tx["label"] == "illicit", "amount"]
    assert illicit.between(lo, hi).mean() > 0.85


def test_illicit_types_are_not_only_transfers(data):
    ds, _, _ = data
    ill = ds.transactions[ds.transactions["label"] == "illicit"]
    assert (ill["tx_type"] == "payment").mean() > 0.05


def test_model_is_not_near_perfect_and_not_driven_by_age(data):
    ds, X, y = data
    steps = ds.transactions["time_step"].to_numpy()
    train, test = steps <= 60, steps > 75
    rf = RandomForestClassifier(n_estimators=150, min_samples_leaf=2, class_weight="balanced_subsample",
                                n_jobs=-1, random_state=0).fit(X[train], y[train])
    pr_auc = average_precision_score(y[test], rf.predict_proba(X[test])[:, 1])
    assert pr_auc < 0.95, "synthetic task became trivially separable again"
    assert pr_auc > 5 * y[test].mean(), "signal vanished: model no better than prevalence"
    imp = dict(zip(X.columns, rf.feature_importances_))
    assert max(imp.values()) < 0.35
    assert imp["sender_account_age_days"] + imp["receiver_account_age_days"] < 0.15
