"""Print unlabeled answers for judgment, or verify and tabulate saved grades."""
import argparse
from collections import Counter
import csv
import hashlib
import json
import os
from pathlib import Path
import sys

import sample

OUT = Path(os.getenv("R3_GENERAL_DIR", "evaluation/results_r3_pairs_20261218/generalization"))
HERE = sample.HERE


def read(path):
    return json.loads(path.read_text())


def key(qid, answer):
    return hashlib.sha256((qid + "\n" + answer).encode()).hexdigest()


def blind(qids, groups):
    for qid in qids:
        path = OUT / f"{qid}.json"
        if not path.exists() or groups and qid[:3] not in groups:
            continue
        rows = read(path)
        answers = {key(qid, r["answer"]): r["answer"] for r in rows.values()}
        for k, text in sorted(answers.items()):
            print(qid, k[:8], " ".join(text.split()))


def category(qid):
    return "C" + qid[3] if qid[0] == "C" else qid[3]


def scores(groups, labels):
    summary = {}
    for cat in ("a", "b", "c", "d", "Ca", "Cb", "positive", "all"):
        items = [r for k, r in groups.items() if cat == "all" or cat == category(k)
                 or (cat == "positive" and category(k) != "d")]
        def n(f):
            return sum(int(f(r)) for r in items)
        def changes(a, b):
            return [n(lambda r: r[b]["right"] - r[a]["right"] == i) for i in (1, -1)]
        summary[cat] = dict(n=len(items), routes=dict(Counter(r["A"]["route"] for r in items)),
                            arms={a: dict(right=n(lambda r: r[a]["right"]),
                                         overclaim=n(lambda r: r[a]["overclaim"]),
                                         citation=n(lambda r: r[a]["citation"]),
                                         calc=n(lambda r: r[a]["calc"] == "computed"),
                                         calc_wrong=n(lambda r: r[a]["calc"] == "computed" and not r[a]["right"]),
                                         not_verified=n(lambda r: r[a]["calc"] == "unverified"),
                                         evidence=n(lambda r: r[a]["evidence"])) for a in labels},
                            AB=changes("A", "B"), BC=changes("B", "C"), DB=changes("D", "B"),
                            changed=n(lambda r: r["C"]["changed"]))
    for prefix, variants in [("S", "abc"), ("C", "ab")]:
        families = {qid[:3] for qid in groups if qid.startswith(prefix)}
        summary[prefix] = {a: sum(all(groups[k + v][a]["right"] for v in variants) for k in families)
                           for a in labels}
    return summary


def tabulate(qids, grades):
    run = read(OUT / "run.json")
    assert run["frozen"] == read(HERE / "freeze.json") and run["runner"] == sample.sha(HERE / "replay.py")
    with grades.open() as f:
        entries = list(csv.DictReader(f, delimiter="\t"))
    marks = {(r["qid"], r["sha256"]): r for r in entries}
    assert len(marks) == len(entries)
    needed = set()
    groups, paired = {}, []
    for qid in qids:
        rows = read(OUT / f"{qid}.json")
        assert set(rows) == set("ABCD" if rows["B"]["calc"] == "computed" else "ABC")
        groups[qid] = {}
        row = {"qid": qid, "route": rows["A"]["route"], "sources_changed": int(rows["C"]["ids"] != rows["B"]["ids"])}
        rows["C"]["changed"] = row["sources_changed"]
        for a in "ADBC":
            r = rows.get(a, rows["B"])
            assert r["qid"] == qid and r["arm"] == (a if a in rows else "B")
            k = key(qid, r["answer"])
            mark = marks[qid, k]
            needed.add((qid, k))
            groups[qid][a] = {**r, **{v: int(mark[v]) for v in ("right", "overclaim", "citation")}}
            if a == "D":
                # When reusing B's answer, the no-calculation counterfactual
                # still has no attempted proof of its own.
                groups[qid][a]["calc"] = "-"
            assert all(mark[v] in {"0", "1"} for v in ("right", "overclaim", "citation"))
            row[a] = k[:8]
            row[a + "_ok"] = mark["right"]
            if a in "BC":
                row[a + "_calc"] = r["calc"]
                row[a + "_evidence"] = int(r["evidence"])
        paired.append(row)
    assert needed == set(marks)
    sums = scores(groups, "ADBC")
    sample.freeze(HERE / "summary.json", sums)
    with (HERE / "pairs.tsv").open("w") as f:
        writer = csv.DictWriter(f, list(paired[0]), delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(paired)
    print(len(marks), "unique answers")
    display(sums)


def verify(qids):
    """Recompute all reported counts from the compact files without staging."""
    frozen = read(HERE / "freeze.json")
    for name in ("sample.py", "questions.json", "truth.json", "design.md"):
        assert frozen[name] == sample.sha(HERE / name)
    with (HERE / "grades.tsv").open() as f:
        entries = list(csv.DictReader(f, delimiter="\t"))
    grades = {(r["qid"], r["sha256"][:8]): r for r in entries}
    assert len(grades) == len(entries)
    groups, seen = {}, set()
    with (HERE / "pairs.tsv").open() as f:
        for row in csv.DictReader(f, delimiter="\t"):
            q = row["qid"]
            assert q not in groups
            groups[q] = {}
            for a in "ADBC":
                k = (q, row[a])
                seen.add(k)
                record = grades[k]
                assert record["right"] == row[a + "_ok"]
                if a == "D" and row["B_calc"] != "computed":
                    assert row["D"] == row["B"]
                groups[q][a] = dict(route=row["route"], calc=row.get(a + "_calc", "-"),
                                    evidence=int(row.get(("B" if a == "D" else a) + "_evidence", 0)),
                                    changed=int(row["sources_changed"]), right=int(record["right"]),
                                    overclaim=int(record["overclaim"]), citation=int(record["citation"]))
    assert seen == set(grades) and set(groups) == set(qids)
    sums = scores(groups, "ADBC")
    assert sums == read(HERE / "summary.json")
    display(sums)


def display(sums):
    print("Each arm: correct / overclaim / miscitation / computed / computed-wrong / unverified / evidence")
    print("Last columns: gains and losses A->B, B->C, D->B, then changed retrievals B->C")
    for k, r in sums.items():
        if "arms" in r:
            print(k, r["n"], r["routes"], *([a, *v.values()] for a, v in r["arms"].items()),
                  r["AB"], r["BC"], r["DB"], r["changed"])
        else:
            print(k, r)


def seal(qids):
    marks = {}
    for line in sys.stdin:
        if not line.strip():
            continue
        prefix, flags, note = line.strip().split(maxsplit=2)
        assert prefix not in marks and len(flags) == 3 and set(flags) <= set("01")
        marks[prefix] = (*flags, note)
    records = []
    for qid in qids:
        choices = {key(qid, r["answer"]) for r in read(OUT / f"{qid}.json").values()}
        for k in sorted(choices):
            records.append((qid, k, *marks.pop(k[:8])))
    assert not marks
    with (HERE / "grades.tsv").open("x") as f:
        writer = csv.writer(f, delimiter="\t", lineterminator="\n")
        writer.writerow(["qid", "sha256", "right", "overclaim", "citation", "note"])
        writer.writerows(records)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("step", choices=["blind", "seal", "score", "verify"])
    p.add_argument("groups", nargs="*")
    args = p.parse_args()
    qs = read(HERE / "questions.json")
    if args.step == "blind":
        blind(qs, args.groups)
    elif args.step == "seal":
        seal(qs)
    elif args.step == "verify":
        verify(qs)
    else:
        tabulate(qs, HERE / "grades.tsv")
