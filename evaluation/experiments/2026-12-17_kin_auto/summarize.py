"""Reproduce the main counts from the saved files with Python's standard library."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(file, delimiter=","):
    with (HERE / file).open() as f:
        return list(csv.DictReader(f, delimiter=delimiter))


def main():
    frozen = json.loads((HERE / "frozen.json").read_text())
    for f, expected in frozen.items():
        assert hashlib.sha256((HERE / f).read_bytes()).hexdigest() == expected
    grades = {}
    for path in ("judgments.tsv", "direction_judgments.tsv", "replay_judgments.tsv"):
        for grade in read(path, "\t"):
            key = grade["prompt_sha256"][:12]
            assert key not in grades
            grades[key] = (grade["qid"], grade["correct"])
    used = set()
    summary = json.loads((HERE / "summary.json").read_text())
    base = read("scores.csv")
    extra = read("extra_scores.csv")
    assert len(base) == len(extra) == len({r["qid"] for r in base})
    for a, b in zip(base, extra):
        assert all(b[k] == v for k, v in a.items() if k in b)
        for r in (a, b):
            for field, key in r.items():
                if field.endswith("_key") and key:
                    assert grades[key] == (a["qid"], r[field[:-4]])
                    used.add(key)
    assert used == grades.keys()
    print(len(used), "unique graded prompts")
    for name, report in summary.items():
        rows = [dict(a, **b) for a, b in zip(base, extra) if a["dataset"] == name]
        assert len(rows) == report["n"] and len({r["group"] for r in rows}) == report["groups"]
        print(name, len(rows), "cases /", report["groups"], "groups", Counter(r["status"] for r in rows))
        for arm in [*report["totals"], "original_auto", "full_auto", "G", "G2"]:
            if not rows[0][arm]:
                continue
            successes = sum(int(r[arm]) for r in rows)
            if arm in report["totals"]:
                assert successes == report["totals"][arm]
            wins = sum(r[arm] > r["plain"] for r in rows)
            losses = sum(r[arm] < r["plain"] for r in rows)
            print(f"  {arm:14s} {successes:2d} correct, +{wins} -{losses} vs plain")
    for dataset, r in json.loads((HERE / "routing.json").read_text()).items():
        means = " ".join(f"{k}={v:.2%}" for k, v in r["mean"].items() if k != "y")
        print(dataset, r["n"], means)


if __name__ == "__main__":
    main()
