"""Recompute the paired comparisons from the shareable per-question table with NumPy only."""
import csv
import json
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ARMS = ["N", "L0", "L1", "B0", "B1", "A0", "A1", "D0", "D1"]
ALL = ARMS + ["H"]
PAIRS = [(a, "N") for a in ALL[1:]] + [
    ("D1", "D0"), ("D1", "A1"), ("A1", "B1"), ("B1", "L1"), ("L1", "L0"),
    ("A1", "A0"), ("B1", "B0"), ("D0", "A0"), ("A0", "B0"), ("B0", "L0"),
    ("L0", "D1"), ("L1", "D1"), ("H", "D1"), ("H", "L0")]
SEED = 20261217


def summarize(group, records):
    vals = np.array([[[float(r[a + suffix]) for suffix in ("_x", "_y")] for a in ALL] for r in records])
    assert np.all((0 <= vals) & (vals <= 1))
    _, ix, counts = np.unique([r["cluster"] for r in records], return_inverse=True, return_counts=True)
    n = len(counts)
    assert n == {"v3": 77, "gt": 500, "dev": 113}[group]
    draws = None
    if group != "dev":
        # One shared cluster draw per replicate. Keep all the questions within a drawn cluster.
        rng = np.random.default_rng(SEED)
        weights = rng.multinomial(n, np.full(n, 1 / n), size=10000)
        sums = np.zeros((n, len(ALL), 2))
        np.add.at(sums, ix, vals)
        totals = weights @ sums.reshape(n, -1)
        draws = (totals / (weights @ counts)[:, None]).reshape(-1, len(ALL), 2)
    means = dict(zip(ALL, vals.mean(axis=0).tolist()))
    pairs = {}
    for a, b in PAIRS:
        i, j = ALL.index(a), ALL.index(b)
        ds = vals[:, i] - vals[:, j]
        stats = {"delta_pp": (ds.mean(axis=0)*100).tolist(), "up": (ds > 0).sum(axis=0).tolist(),
                 "down": (ds < 0).sum(axis=0).tolist()}
        if draws is not None:
            ci = np.percentile((draws[:, i] - draws[:, j])*100, [2.5, 97.5], axis=0)
            stats["ci95_pp"] = ci.T.tolist()
        pairs[a + "-" + b] = stats
    return {"n": len(records), "means": means, "pairs": pairs}


def report(rows):
    result = {}
    for group in ("v3", "gt", "dev"):
        records = [r for r in rows if r["dataset"] == group]
        assert len(records) == len({r["qid"] for r in records}) == {"v3": 154, "gt": 500, "dev": 113}[group]
        result[group] = summarize(group, records)
    return result


if __name__ == "__main__":
    with (HERE / "scores.csv").open() as f:
        print(json.dumps(report(list(csv.DictReader(f))), indent=2))
