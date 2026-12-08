"""Train and evaluate models on the REAL Elliptic dataset.

Protocol (fixed in advance, see docs/methodology.md):
  train  time steps 1-29
  val    time steps 30-34   (decision threshold chosen here)
  test   time steps 35-49   (scored once)
  unknown labels are excluded from fitting and evaluation.

Usage:
  python -m scripts.train_elliptic --raw /path/to/elliptic_bitcoin_dataset [--features all|local]
  python -m scripts.train_elliptic --search ~ /mnt/c/Users   # locate the files first
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from app.ml import elliptic
from app.ml.train import Split, train_and_evaluate

ROOT = Path(__file__).resolve().parents[2]


def run(raw_dir: str | Path, out_dir: str | Path, feature_set: str = "all", algorithms=None):
    data = elliptic.load(raw_dir)
    cols = elliptic.FEATURE_COLS if feature_set == "all" else elliptic.LOCAL_COLS
    s = elliptic.DEFAULT_SPLIT
    split = Split(train=s["train"], val=s["val"], test=s["test"])
    meta = {
        "data_summary": data.summary(),
        "feature_set": feature_set,
        "same_step_edge_share": elliptic.edges_within_time_steps(data),
    }
    return train_and_evaluate(
        data.nodes[cols], data.nodes["label"].to_numpy(), data.nodes["time_step"].to_numpy(), split,
        dataset=f"elliptic_{feature_set}", dataset_kind="elliptic", out_dir=out_dir,
        algorithms=algorithms, extra_meta=meta,
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=str(ROOT / "data" / "raw" / "elliptic"))
    ap.add_argument("--out", default=str(ROOT / "artifacts" / "models"))
    ap.add_argument("--features", choices=["all", "local"], default="all")
    ap.add_argument("--search", nargs="*", help="directories to search for the Elliptic files")
    a = ap.parse_args()
    if a.search is not None:
        found = elliptic.find_dataset_dir([Path(p) for p in (a.search or [Path.home()])])
        print(found or "Elliptic files not found in the given directories")
        raise SystemExit(0 if found else 1)
    res = run(a.raw, a.out, a.features)
    print(json.dumps(res.models and {k: v["test"]["f1"] for k, v in res.models.items()}, indent=2))
    for algo, info in res.models.items():
        t = info["test"]
        print(f"[ELLIPTIC/{a.features}] {algo:20s} P={t['precision']:.3f} R={t['recall']:.3f} "
              f"F1={t['f1']:.3f} ROC-AUC={t['roc_auc']:.3f} PR-AUC={t['pr_auc']:.3f}")
    for algo, why in res.skipped.items():
        print(f"[ELLIPTIC] {algo} SKIPPED: {why}")
