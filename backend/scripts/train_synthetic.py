"""Train and evaluate models on the SYNTHETIC dataset (pipeline demonstration only).

Chronological split by day: train days 1-60, validate 61-75, test 76-90.
Usage: python -m scripts.train_synthetic
"""
import argparse
from pathlib import Path

from app.data.synthetic_generator import DISCLAIMER, load_saved
from app.ml.features import build_features
from app.ml.train import Split, train_and_evaluate

ROOT = Path(__file__).resolve().parents[2]

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "data" / "synthetic"))
    ap.add_argument("--out", default=str(ROOT / "artifacts" / "models"))
    a = ap.parse_args()
    d = Path(a.data)
    tx, acc, _, manifest = load_saved(d)
    X = build_features(tx, acc)
    y = (tx["label"] == "illicit").astype(int).to_numpy()
    days = manifest["config"]["days"]
    split = Split(train=(1, int(days * 2 / 3)), val=(int(days * 2 / 3) + 1, int(days * 5 / 6)),
                  test=(int(days * 5 / 6) + 1, days))
    res = train_and_evaluate(X, y, tx["time_step"].to_numpy(), split, "synthetic", "synthetic",
                             out_dir=a.out, extra_meta={"disclaimer": DISCLAIMER})
    print("[SYNTHETIC] results on held-out test days (NOT real-world performance)")
    for algo, info in res.models.items():
        t = info["test"]
        print(f"  {algo:20s} P={t['precision']:.3f} R={t['recall']:.3f} F1={t['f1']:.3f} "
              f"ROC-AUC={t['roc_auc']:.3f} PR-AUC={t['pr_auc']:.3f} (prevalence {t['prevalence']:.3f})")
    for algo, why in res.skipped.items():
        print(f"  {algo:20s} SKIPPED: {why}")
