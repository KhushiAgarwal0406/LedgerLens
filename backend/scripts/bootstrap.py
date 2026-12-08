"""One-command setup: migrate, generate/train if needed, load, register and score.

Usage (from backend/):
  python -m scripts.bootstrap                         # synthetic dataset
  python -m scripts.bootstrap --elliptic /path/to/elliptic_bitcoin_dataset
  python -m scripts.bootstrap --retrain               # force retraining of the synthetic models

Steps
  1. alembic upgrade head
  2. synthetic: generate data (if missing) -> train LR / RF / XGBoost (if missing)
     -> load into the DB -> build feature store -> register models -> score all
  3. elliptic (optional): train both feature sets (if missing) -> load -> register -> score
"""
from __future__ import annotations

import argparse
import logging
import subprocess
import sys
import time
from pathlib import Path

from app.config import get_settings
from app.database import session_factory
from app.services import loader, ml_service

BACKEND = Path(__file__).resolve().parents[1]
log = logging.getLogger("bootstrap")


def sh(*args: str) -> None:
    log.info("$ %s", " ".join(args))
    subprocess.run([sys.executable, *args], cwd=BACKEND, check=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--elliptic", help="directory with the three Elliptic CSV files")
    ap.add_argument("--retrain", action="store_true")
    ap.add_argument("--skip-synthetic", action="store_true")
    a = ap.parse_args()
    logging.basicConfig(level="INFO", format="%(asctime)s %(levelname)s %(message)s")
    s = get_settings()
    t0 = time.time()
    sh("-m", "alembic", "upgrade", "head")

    if not a.skip_synthetic:
        if not (s.data_dir / "synthetic" / "manifest.json").exists():
            sh("-m", "scripts.generate_synthetic")
        if a.retrain or not (s.artifacts_dir / "synthetic" / "summary.json").exists():
            sh("-m", "scripts.train_synthetic")
        with session_factory()() as db:
            loader.load_synthetic(db)
            ml_service.clear_caches()
            ml_service.register_models(db, "synthetic")
            log.info("scored: %s", ml_service.score_dataset(db, "synthetic"))

    if a.elliptic:
        for fs in ("all", "local"):
            if a.retrain or not (s.artifacts_dir / f"elliptic_{fs}" / "summary.json").exists():
                sh("-m", "scripts.train_elliptic", "--raw", a.elliptic, "--features", fs)
        with session_factory()() as db:
            loader.load_elliptic(db, a.elliptic)
            ml_service.clear_caches()
            ml_service.register_models(db, "elliptic")
            log.info("scored: %s", ml_service.score_dataset(db, "elliptic"))
    log.info("bootstrap finished in %.1fs", time.time() - t0)


if __name__ == "__main__":
    main()
