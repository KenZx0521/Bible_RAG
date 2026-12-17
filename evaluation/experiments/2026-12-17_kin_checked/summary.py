"""Offline summary with paired, cluster-resampled descriptive intervals. No model or database."""
from collections import defaultdict
import csv
from pathlib import Path
import random

HERE = Path(__file__).resolve().parent


def interval(rows, suffix):
    groups = defaultdict(list)
    for r in rows:
        groups[r["group"]].append(int(r["checked" + suffix]) - int(r["baseline" + suffix]))
    rng = random.Random(20261217)
    values = []
    for _ in range(10000):
        d = [x for group in rng.choices(list(groups.values()), k=len(groups)) for x in group]
        values.append(100 * sum(d) / len(d))
    values.sort()
    return [round(values[i], 1) for i in (249, 9749)]


def main():
    with (HERE / "scores.csv").open() as f:
        rows = list(csv.DictReader(f))
    with (HERE / "judgments.tsv").open() as f:
        grades = {(r["qid"], r["answer_sha256"][:12]): r["correct"] for r in csv.DictReader(f, delimiter="\t")}
    with (HERE.parent / "2026-12-17_kin_evidence/repeat_scores.csv").open() as f:
        prev = {r["qid"]: r for r in csv.DictReader(f)}
    assert len(rows) == len(prev) == len({r["qid"] for r in rows})
    used = set()
    for r in rows:
        k = r["qid"]
        assert r["group"] == prev[k]["group"] and r["dataset"] == prev[k]["dataset"]
        assert bool(int(r["changed"])) == (r["base_key"] != r["key"])
        assert bool(int(r["direct"])) == bool(r["proof_sha"]) == bool(r["units"])
        for s in ("", "2"):
            assert r["baseline"+s] == prev[k]["full"+s]
            for arm, old, h in [("linked", "baseline", r["linked_sha"+s]), ("checked", "linked", r["proof_sha"])]:
                if h:
                    used.add((k, h))
                assert r[arm+s] == (grades[k, h] if h else r[old+s])
    assert grades.keys() == used
    for name in ("v3", "fresh", "challenge"):
        sub = [r for r in rows if r["dataset"] == name]
        missed = [r for r in sub if r["before"] in ("first", "second")]
        active = {"pair", "relative", "quotes_only"}
        print(name, len(sub), "clusters", len({r["group"] for r in sub}),
              "cards", sum(r["before"] in active for r in sub), "->", sum(r["after"] in active for r in sub),
              "direct", sum(int(r["direct"]) for r in sub),
              "recovered", sum(r["after"] in active for r in missed), "/", len(missed))
        for arm in ("baseline", "linked", "checked"):
            print(arm, [sum(int(r[arm+s]) for r in sub) for s in ("", "2")],
                  "flips", [r["qid"][-4:] for r in sub if r[arm] != r[arm+"2"]])
        for s in ("", "2"):
            for a, b in (("baseline", "linked"), ("linked", "checked"), ("baseline", "checked")):
                changed = [(r["qid"], int(r[b+s]) - int(r[a+s])) for r in sub]
                print(a, b, "wins", [k[-4:] for k, d in changed if d > 0],
                      "losses", [k[-4:] for k, d in changed if d < 0])
            if name == "v3":
                print("interval (pp)", interval(sub, s), "remaining",
                      [r["qid"][-3:] for r in sub if not int(r["checked"+s])])


if __name__ == "__main__":
    main()
