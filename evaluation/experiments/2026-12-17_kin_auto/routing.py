"""Recompute query-only switching on paired source scores. No calls to a model or a store."""
import csv
import json
import subprocess
from pathlib import Path

import numpy as np

from reader import HERE, ROOT, existing, relevant
from solve import specific


def paired(rows, a, b, bootstrap):
    d = np.array([r[a] - r[b] for r in rows])
    result = {"pp": round(100*d.mean(), 4), "wins": int(sum(d > 0)), "losses": int(sum(d < 0))}
    if bootstrap:
        _, group, counts = np.unique([r["group"] for r in rows], return_inverse=True, return_counts=True)
        sums = np.bincount(group, weights=d)
        n = len(counts)
        rng = np.random.default_rng(20261217)
        weights = rng.multinomial(n, np.full(n, 1/n), size=10000)
        interval = np.percentile((weights @ sums) / (weights @ counts) * 100, [2.5, 97.5])
        result["ci"] = interval.round(3).tolist()
    return result


def main():
    loader = ("import sys,json; sys.path.insert(0, 'evaluation/experiments/2026-11-03_kg_walk_eval'); "
              "from complex_eval import load_questions; print(json.dumps(load_questions()))")
    dev = json.loads(subprocess.check_output(["evaluation/.venv/bin/python", "-c", loader]))
    questions = {
        "v3": existing(),
        "dev": {q["qid"]: q["question"] for q in dev},
        "gt": {q["question_id"]: q["question"] for q in json.loads(Path("ground_truth.v2.json").read_text())["questions"]}}
    with (HERE.parent / "2026-12-17_kg_ablation/scores.csv").open() as f:
        table = list(csv.DictReader(f))
    result = {}
    all_rows = []
    for dataset, qs in questions.items():
        records = []
        for r in table:
            if dataset != r["dataset"]:
                continue
            key = r["qid"]
            q = qs[key]
            base = {arm: float(r[arm + "_x"]) for arm in ("N", "D0", "D1")}
            basic, narrow = relevant(q), specific(q)
            chosen = "D1" if basic else "D0"
            result_row = dict(dataset=dataset, qid=key, group=r["cluster"], **base,
                              basic=int(basic), narrow=int(narrow), gate=base[chosen],
                              strict=base["D1" if narrow else "D0"],
                              selective=base["D1" if basic else "N"], y=float(r[chosen + "_y"]))
            records.append(result_row)
        assert len(records) == len(qs)
        result[dataset] = dict(n=len(records), read=sum(r["basic"] for r in records),
                               narrow=sum(r["narrow"] for r in records),
                               mean={k: np.mean([r[k] for r in records]) for k in ("N", "D0", "D1", "gate", "strict", "selective", "y")},
                               contrasts={a + "-" + b: paired(records, a, b, dataset != "dev")
                                          for a in ("gate", "strict", "selective") for b in ("N", "D1")})
        all_rows.extend(records)
    print(json.dumps(result, ensure_ascii=False))
    with (ROOT / "routing.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(all_rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(all_rows)
    (ROOT / "routing.json").write_text(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
