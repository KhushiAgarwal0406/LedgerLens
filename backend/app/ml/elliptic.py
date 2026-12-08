"""Loading and validating the REAL Elliptic Bitcoin dataset.

The expected files are the public release (Weber et al., 2019):

    elliptic_txs_features.csv   no header; 167 columns:
                                txId, time_step, 93 local features, 72 aggregated features
    elliptic_txs_classes.csv    header txId,class; class in {"1", "2", "unknown"}
    elliptic_txs_edgelist.csv   header txId1,txId2 (directed flow txId1 -> txId2)

Column naming. The features are anonymised in the release, so they are
named by position: local_01..local_93 and agg_01..agg_72. Nothing more can
honestly be said about what each one means, and SHAP explanations for
Elliptic therefore cite these positional names.

Labels: "1" = illicit -> 1, "2" = licit -> 0, "unknown" -> -1. Unknown rows
are never treated as licit. They are excluded from training and evaluation,
and are scored only for display.

Every structural assumption is checked by `validate`, which raises a
`SchemaError` with a specific message instead of failing silently.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

FEATURES_FILE = "elliptic_txs_features.csv"
CLASSES_FILE = "elliptic_txs_classes.csv"
EDGES_FILE = "elliptic_txs_edgelist.csv"

N_LOCAL = 93
N_AGG = 72
LOCAL_COLS = [f"local_{i:02d}" for i in range(1, N_LOCAL + 1)]
AGG_COLS = [f"agg_{i:02d}" for i in range(1, N_AGG + 1)]
FEATURE_COLS = LOCAL_COLS + AGG_COLS  # 165 features (time_step kept separately)
LABEL_MAP = {"1": 1, "2": 0, "unknown": -1}

DEFAULT_SPLIT = {"train": (1, 29), "val": (30, 34), "test": (35, 49)}


class SchemaError(ValueError):
    """The files do not match the documented Elliptic layout."""


@dataclass
class EllipticData:
    nodes: pd.DataFrame  # txId, time_step, label, 165 feature columns
    edges: pd.DataFrame  # txId1, txId2

    @property
    def labelled(self) -> pd.DataFrame:
        return self.nodes[self.nodes["label"] >= 0]

    def summary(self) -> dict:
        lab = self.nodes["label"]
        return {
            "nodes": int(len(self.nodes)),
            "edges": int(len(self.edges)),
            "time_steps": int(self.nodes["time_step"].nunique()),
            "illicit": int((lab == 1).sum()),
            "licit": int((lab == 0).sum()),
            "unknown": int((lab == -1).sum()),
            "features": len(FEATURE_COLS),
        }


def find_dataset_dir(candidates: list[Path]) -> Path | None:
    """First directory (searched recursively) that contains all three files."""
    for base in candidates:
        base = Path(base).expanduser()
        if not base.exists():
            continue
        for hit in base.rglob(FEATURES_FILE):
            d = hit.parent
            if (d / CLASSES_FILE).exists() and (d / EDGES_FILE).exists():
                return d
    return None


def load(raw_dir: str | Path) -> EllipticData:
    raw = Path(raw_dir)
    for f in (FEATURES_FILE, CLASSES_FILE, EDGES_FILE):
        if not (raw / f).exists():
            raise FileNotFoundError(f"Missing Elliptic file: {raw / f}")

    feats = pd.read_csv(raw / FEATURES_FILE, header=None)
    if feats.shape[1] != 2 + N_LOCAL + N_AGG:
        raise SchemaError(
            f"{FEATURES_FILE}: expected {2 + N_LOCAL + N_AGG} columns, found {feats.shape[1]}"
        )
    feats.columns = ["txId", "time_step"] + FEATURE_COLS
    feats[FEATURE_COLS] = feats[FEATURE_COLS].astype(np.float32)

    classes = pd.read_csv(raw / CLASSES_FILE, dtype={"class": str})
    edges = pd.read_csv(raw / EDGES_FILE)
    return validate(feats, classes, edges)


def validate(feats: pd.DataFrame, classes: pd.DataFrame, edges: pd.DataFrame) -> EllipticData:
    if list(classes.columns) != ["txId", "class"]:
        raise SchemaError(f"{CLASSES_FILE}: expected columns ['txId', 'class'], got {list(classes.columns)}")
    if list(edges.columns) != ["txId1", "txId2"]:
        raise SchemaError(f"{EDGES_FILE}: expected columns ['txId1', 'txId2'], got {list(edges.columns)}")
    if not feats["txId"].is_unique:
        raise SchemaError("Duplicate txId in features file")
    if not classes["txId"].is_unique:
        raise SchemaError("Duplicate txId in classes file")
    bad = set(classes["class"].astype(str)) - set(LABEL_MAP)
    if bad:
        raise SchemaError(f"Unexpected class values: {sorted(bad)}")
    ts = feats["time_step"]
    if not (np.issubdtype(ts.dtype, np.integer) and ts.between(1, 49).all()):
        raise SchemaError("time_step must be integers in 1..49")
    if feats[FEATURE_COLS].isna().any().any():
        raise SchemaError("Features contain missing values")

    ids = set(feats["txId"])
    if set(classes["txId"]) != ids:
        raise SchemaError("txIds in classes file do not match txIds in features file")
    if not (edges["txId1"].isin(ids).all() and edges["txId2"].isin(ids).all()):
        raise SchemaError("Edge list references txIds that are not in the features file")
    dup_edges = edges.duplicated().sum()
    if dup_edges:
        edges = edges.drop_duplicates().reset_index(drop=True)

    labels = classes.set_index("txId")["class"].astype(str).map(LABEL_MAP)
    nodes = feats.copy()
    nodes.insert(2, "label", nodes["txId"].map(labels).astype(int))
    return EllipticData(nodes=nodes, edges=edges.reset_index(drop=True))


def edges_within_time_steps(data: EllipticData) -> float:
    """Share of edges whose endpoints are in the same time step (expected ~1.0)."""
    step = data.nodes.set_index("txId")["time_step"]
    return float((data.edges["txId1"].map(step) == data.edges["txId2"].map(step)).mean())
