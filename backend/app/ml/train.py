"""Model training with chronological splits.

Protocol (applies to both datasets):
  1. Split by time: train on the earliest period, choose the decision
     threshold on the next period (validation), and report results on the
     latest period (test). Random shuffling would let the model "see the
     future" and inflate scores.
  2. Rows with unknown labels (-1) are dropped before fitting and evaluation.
  3. Class imbalance is handled with class weights
     (LogisticRegression / RandomForest: class_weight; XGBoost:
     scale_pos_weight = negatives / positives). No resampling is done.
  4. The test split is scored exactly once, after all choices are fixed.
  5. Every number written to metrics.json comes from that single scoring.

XGBoost is optional at import time. If the package is missing, it is
skipped and the skip is recorded in the output (it is never silently
replaced).
"""

from __future__ import annotations

import json
import platform
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from .evaluate import best_f1_threshold, classification_report

try:  # optional dependency
    import xgboost  # type: ignore

    HAS_XGBOOST = True
except Exception:  # pragma: no cover - depends on environment
    xgboost = None
    HAS_XGBOOST = False


@dataclass
class Split:
    train: tuple[int, int]
    val: tuple[int, int]
    test: tuple[int, int]

    def masks(self, steps: np.ndarray) -> dict[str, np.ndarray]:
        out = {}
        for name in ("train", "val", "test"):
            lo, hi = getattr(self, name)
            out[name] = (steps >= lo) & (steps <= hi)
        return out

    def validate(self) -> None:
        if not (self.train[1] < self.val[0] and self.val[1] < self.test[0]):
            raise ValueError("Splits must be chronological and non-overlapping: train < val < test")


def model_factories(seed: int, pos_weight: float) -> dict[str, Callable[[], object]]:
    f: dict[str, Callable[[], object]] = {
        "logistic_regression": lambda: make_pipeline(
            StandardScaler(),
            LogisticRegression(class_weight="balanced", max_iter=5000, C=1.0),
        ),
        "random_forest": lambda: RandomForestClassifier(
            n_estimators=300, min_samples_leaf=2, class_weight="balanced_subsample",
            n_jobs=-1, random_state=seed,
        ),
    }
    if HAS_XGBOOST:
        f["xgboost"] = lambda: xgboost.XGBClassifier(
            n_estimators=400, max_depth=6, learning_rate=0.05, subsample=0.8,
            colsample_bytree=0.8, scale_pos_weight=pos_weight, eval_metric="aucpr",
            random_state=seed, n_jobs=-1, tree_method="hist",
        )
    return f


@dataclass
class TrainResult:
    dataset: str
    dataset_kind: str
    models: dict[str, dict] = field(default_factory=dict)
    skipped: dict[str, str] = field(default_factory=dict)


def train_and_evaluate(
    X: pd.DataFrame,
    y: np.ndarray,
    steps: np.ndarray,
    split: Split,
    dataset: str,
    dataset_kind: str,
    out_dir: str | Path | None = None,
    seed: int = 42,
    algorithms: list[str] | None = None,
    extra_meta: dict | None = None,
) -> TrainResult:
    split.validate()
    y = np.asarray(y).astype(int)
    steps = np.asarray(steps)
    known = y >= 0  # drop unknown labels everywhere
    X, y, steps = X.loc[known], y[known], steps[known]
    m = split.masks(steps)
    for name, mask in m.items():
        if mask.sum() == 0:
            raise ValueError(f"{name} split is empty")
        if y[mask].sum() == 0:
            raise ValueError(f"{name} split has no positive examples")

    Xtr, ytr = X[m["train"]], y[m["train"]]
    pos_weight = float((ytr == 0).sum() / max((ytr == 1).sum(), 1))
    factories = model_factories(seed, pos_weight)
    wanted = algorithms or ["logistic_regression", "random_forest", "xgboost"]
    result = TrainResult(dataset, dataset_kind)
    for algo in wanted:
        if algo not in factories:
            result.skipped[algo] = "xgboost package not installed" if algo == "xgboost" else "unknown algorithm"
            continue
        model = factories[algo]()
        t0 = time.perf_counter()
        model.fit(Xtr, ytr)
        fit_s = time.perf_counter() - t0
        p_val = model.predict_proba(X[m["val"]])[:, 1]
        thr = best_f1_threshold(y[m["val"]], p_val)
        val_report = classification_report(y[m["val"]], p_val, thr)
        # --- test split: scored once, after threshold is fixed ---
        p_test = model.predict_proba(X[m["test"]])[:, 1]
        test_report = classification_report(y[m["test"]], p_test, thr, steps[m["test"]])
        info = {
            "algorithm": algo,
            "dataset": dataset,
            "dataset_kind": dataset_kind,
            "feature_names": list(X.columns),
            "split": {k: list(getattr(split, k)) for k in ("train", "val", "test")},
            "split_sizes": {k: {"n": int(v.sum()), "positives": int(y[v].sum())} for k, v in m.items()},
            "class_weighting": "scale_pos_weight=%.2f" % pos_weight if algo == "xgboost" else "balanced",
            "decision_threshold": thr,
            "threshold_selection": "max F1 on validation split",
            "fit_seconds": round(fit_s, 2),
            "validation": val_report,
            "test": test_report,
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "versions": {"python": platform.python_version(), "sklearn": sklearn.__version__,
                         "xgboost": getattr(xgboost, "__version__", None)},
            "seed": seed,
            **(extra_meta or {}),
        }
        if hasattr(model, "feature_importances_"):
            imp = model.feature_importances_
            info["feature_importance"] = sorted(
                ({"feature": f, "importance": float(v)} for f, v in zip(X.columns, imp)),
                key=lambda d: -d["importance"],
            )[:25]
        result.models[algo] = info
        if out_dir is not None:
            d = Path(out_dir) / dataset / algo
            d.mkdir(parents=True, exist_ok=True)
            joblib.dump(model, d / "model.joblib")
            (d / "metrics.json").write_text(json.dumps(info, indent=2))
    if out_dir is not None:
        summary = {"dataset": dataset, "dataset_kind": dataset_kind, "skipped": result.skipped,
                   "models": {a: {k: i["test"][k] for k in ("precision", "recall", "f1", "roc_auc", "pr_auc")}
                              for a, i in result.models.items()}}
        (Path(out_dir) / dataset / "summary.json").write_text(json.dumps(summary, indent=2))
    return result
