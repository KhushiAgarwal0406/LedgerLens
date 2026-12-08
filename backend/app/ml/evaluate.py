"""Evaluation utilities for imbalanced fraud classification.

Accuracy is deliberately not a headline metric. With about 2% positives, a
model that predicts "never fraud" scores about 98% accuracy and is useless.
The metrics reported focus on the positive (illicit) class:

  precision  of flagged items, how many are illicit
  recall     of illicit items, how many were flagged
  F1         harmonic mean of the two, at the chosen threshold
  ROC-AUC    ranking quality across all thresholds (can look optimistic
             under heavy imbalance)
  PR-AUC     average precision; its no-skill baseline equals the
             prevalence, which is reported next to it
"""

from __future__ import annotations

import numpy as np
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)


def best_f1_threshold(y_true: np.ndarray, proba: np.ndarray) -> float:
    """Threshold that maximises F1 on the given (validation) data.

    Uses the precision-recall curve, i.e. every distinct score is a
    candidate threshold. O(n log n).
    """
    if y_true.sum() == 0:
        raise ValueError("Cannot choose a threshold: no positive examples in validation data")
    prec, rec, thr = precision_recall_curve(y_true, proba)
    f1 = np.where(prec + rec > 0, 2 * prec * rec / np.maximum(prec + rec, 1e-12), 0.0)[:-1]
    return float(thr[int(np.argmax(f1))])


def _downsample(xs: np.ndarray, ys: np.ndarray, n: int = 200) -> list[dict]:
    if len(xs) > n:
        idx = np.unique(np.linspace(0, len(xs) - 1, n).astype(int))
        xs, ys = xs[idx], ys[idx]
    return [{"x": round(float(a), 5), "y": round(float(b), 5)} for a, b in zip(xs, ys)]


def classification_report(
    y_true: np.ndarray, proba: np.ndarray, threshold: float, time_step: np.ndarray | None = None
) -> dict:
    y_true = np.asarray(y_true).astype(int)
    proba = np.asarray(proba, dtype=float)
    pred = (proba >= threshold).astype(int)
    has_both = 0 < y_true.sum() < len(y_true)
    tn, fp, fn, tp = confusion_matrix(y_true, pred, labels=[0, 1]).ravel()
    report = {
        "n": int(len(y_true)),
        "positives": int(y_true.sum()),
        "prevalence": float(y_true.mean()) if len(y_true) else 0.0,
        "threshold": float(threshold),
        "precision": float(precision_score(y_true, pred, zero_division=0)),
        "recall": float(recall_score(y_true, pred, zero_division=0)),
        "f1": float(f1_score(y_true, pred, zero_division=0)),
        "roc_auc": float(roc_auc_score(y_true, proba)) if has_both else None,
        "pr_auc": float(average_precision_score(y_true, proba)) if has_both else None,
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }
    if has_both:
        p, r, _ = precision_recall_curve(y_true, proba)
        fpr, tpr, _ = roc_curve(y_true, proba)
        report["pr_curve"] = _downsample(r[::-1], p[::-1])
        report["roc_curve"] = _downsample(fpr, tpr)
    if time_step is not None:
        per = []
        for step in np.unique(time_step):
            m = time_step == step
            yt, yp = y_true[m], pred[m]
            per.append({
                "time_step": int(step),
                "n": int(m.sum()),
                "positives": int(yt.sum()),
                "flagged": int(yp.sum()),
                "precision": float(precision_score(yt, yp, zero_division=0)) if yp.sum() else None,
                "recall": float(recall_score(yt, yp, zero_division=0)) if yt.sum() else None,
                "f1": float(f1_score(yt, yp, zero_division=0)) if yt.sum() else None,
            })
        report["per_time_step"] = per
    return report
