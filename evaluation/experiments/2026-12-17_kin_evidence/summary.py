"""Verify saved grade joins and recompute paired counts. Standard library only."""
import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f, delimiter="\t" if path.suffix == ".tsv" else ","))


def labels(paths):
    result = {}
    for f in paths:
        for r in read(f):
            key = r["prompt_sha256"][:12]
            assert key not in result
            result[key] = (r["qid"], int(r["correct"]))
    return result


def main():
    old = HERE.parent / "2026-12-17_kin_auto"
    first = labels([*old.glob("*judgments.tsv"), HERE / "judgments.tsv"])
    second = labels([HERE / "repeat_judgments.tsv"])
    rows, repeat = read(HERE / "scores.csv"), read(HERE / "repeat_scores.csv")
    assert len(rows) == len(repeat) == len({r["qid"] for r in rows})
    summary = json.loads((HERE / "summary.json").read_text())
    repeated = set()
    for a, b in zip(rows, repeat):
        assert all(b[k] == v for k, v in a.items() if k in b)
        for arm in summary[a["dataset"]]["totals"]:
            key = a[arm + "_key"]
            assert first[key] == (a["qid"], int(a[arm]))
            if arm in ("plain", "full"):
                assert second[key] == (a["qid"], int(b[arm + "2"]))
                repeated.add(key)
    assert repeated == second.keys()
    for dataset, info in summary.items():
        sub = [dict(r, **s) for r, s in zip(rows, repeat) if r["dataset"] == dataset]
        assert len(sub) == info["n"]
        print(dataset, info["n"], "questions", info["groups"], "groups")
        for key in [*info["totals"], "plain2", "full2"]:
            total = sum(int(r[key]) for r in sub)
            if key in info["totals"]:
                assert total == info["totals"][key]
            print(f"  {key:<10} {total:2d} / {len(sub)}")
        for suffix in ("", "2"):
            differences = [int(r["full"+suffix]) - int(r["plain"+suffix]) for r in sub]
            print("  wins/losses", differences.count(1), differences.count(-1))


if __name__ == "__main__":
    main()
