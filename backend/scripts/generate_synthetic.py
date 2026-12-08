"""Generate the SYNTHETIC AML dataset into data/synthetic/.

Usage: python -m scripts.generate_synthetic [--seed 42] [--out ../data/synthetic]
"""
import argparse
from pathlib import Path

from app.data.synthetic_generator import SyntheticConfig, generate

ROOT = Path(__file__).resolve().parents[2]

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--accounts", type=int, default=1500)
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--out", default=str(ROOT / "data" / "synthetic"))
    a = ap.parse_args()
    ds = generate(SyntheticConfig(seed=a.seed, n_accounts=a.accounts, days=a.days))
    out = ds.save(a.out)
    tx = ds.transactions
    print(f"[SYNTHETIC] wrote {len(ds.accounts)} accounts, {len(tx)} transactions "
          f"({(tx.label == 'illicit').sum()} illicit, {len(ds.patterns)} patterns) to {out}")
