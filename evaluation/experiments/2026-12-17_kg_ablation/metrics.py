"""Paired, post-hoc research metrics. Raw files and responses stay in the local results directory."""
import argparse
import csv
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "2026-12-06_complex_v3"))
sys.path.insert(0, str(HERE.parent / "2026-11-03_kg_walk_eval"))
import v3_eval as v
import complex_eval as dev
from src.gt_v2 import load_ground_truth_v2
from src.slot_coverage import build_ruler
from summarize import ALL, ARMS, PAIRS, report

OUT = Path(os.getenv("ABLATION_DIR", "evaluation/results_kg_ablation_20261217"))
BUILD = "b20261103_615c1ceb"
REPORTS = v.QUESTIONS.parents[2]
META = json.loads((OUT / "run.json").read_text())
assert META["build"] == BUILD
assert hashlib.sha256(v.QUESTIONS.read_bytes()).hexdigest() == META["v3"]
assert hashlib.sha256((HERE / "collect.py").read_bytes()).hexdigest() == META["collect"]
assert hashlib.sha256((HERE / "design.md").read_bytes()).hexdigest() == META["design"]


def read(group):
    rows = list(map(json.loads, (OUT / f"{group}.jsonl").read_text().splitlines()))
    assert len(rows) == len({r["qid"] for r in rows}) == {"gt": 500, "v3": 154, "dev": 113}[group]
    for row in rows:
        arms = row["arms"]
        if row["route"] in ("R1", "R2"):
            assert list(arms) == ["N"]
            row["arms"] = {a: arms["N"] for a in ARMS}
        assert set(row["arms"]) == set(ARMS)
        for arm in row["arms"].values():
            assert 1 <= arm["k"] <= 5 and arm["k"] <= len(arm["ids"]) <= arm["k"]+2
    return rows


def measure(group, rows):
    if group != "gt":
        module = v if group == "v3" else dev
        by_id = {q["qid"]: q for q in module.load_questions()}
        grid = v.load_verse_index(v.CONTRACTS / BUILD, BUILD)
    else:
        gt = load_ground_truth_v2()
        assert gt.sha256 == META["gt_v2"]
        by_id = {q.question_id: q for q in gt.items}
        ruler = build_ruler(gt.slot_universe, BUILD, v.CONTRACTS / BUILD)
    data = []
    for r in rows:
        k = r["qid"]
        q = by_id[k]
        item = {"qid": k, "route": r["route"], "cluster": q["cluster"] if group == "v3" else k,
                "category": q["category"] if group != "gt" else q.question_type}
        for arm in ARMS:
            a = r["arms"][arm]
            src = [r["sources"][i] for i in a["ids"]]
            if group != "gt":
                h = module._hops_hit(q, {"sources": src}, grid)
                x, y = sum(h) / len(h), int(all(h))
            else:
                x, y = ruler.verse_metrics(q, v.parse_sources(src))
            item[arm] = [x, y, len(src), a["chars"]]
        data.append(item)
    return data


def diagnostic(data):
    ids = [r["qid"] for r in data if r["D1"][0] != r["N"][0]]
    (OUT / "diagnostic.json").write_text(json.dumps(ids, indent=2))
    extra = [r["qid"] for r in data if len({r[a][0] for a in ("N", "D1", "L0", "L1")}) > 1]
    (OUT / "exploratory.json").write_text(json.dumps(extra, indent=2))
    print("Diagnostic questions", len(ids), "extended", len(extra))

    other = [r["qid"] for r in data if r["D1"][0] != r["A1"][0]]
    (OUT / "second.json").write_text(json.dumps(other, indent=2))


def answer_scores():
    with (HERE / "judgments.tsv").open() as f:
        reviews = list(csv.DictReader(f, delimiter="\t"))
    grades = {r["prompt_sha256"]: r for r in reviews}
    keys = json.loads((OUT / "arm_keys.json").read_text())
    answers = {}
    for line in (OUT / "answers.jsonl").read_text().splitlines():
        r = json.loads(line)
        key = r["key"]
        assert r["finish"] == "stop" and key not in answers
        assert grades[key]["answer_sha256"] == hashlib.sha256(r["answer"].encode()).hexdigest()
        assert grades[key]["qid"] == r["qid"]
        answers[key] = int(grades[key]["correct"])
    assert len(reviews) == len(grades) == len(answers)
    assert answers.keys() == {k for arms in keys.values() for k in arms.values()}
    result = {}
    for label, arms in (("diagnostic", ["N", "D0", "A1", "D1"]),
                        ("exploratory", ["N", "L0", "L1", "D1"]), ("second", ["A1", "D1"])):
        ids = json.loads((OUT / f"{label}.json").read_text())
        assert all(grades[keys[q][a]]["qid"] == q for q in ids for a in arms)
        result[label] = {"n": len(ids), "correct": {
            a: [q for q in ids if answers[keys[q][a]]] for a in arms}}
    return result, {q: {a: answers[k] for a, k in arms.items()} for q, arms in keys.items()}


def check_archives(group, rows):
    if group == "v3":
        folder = v.QUESTIONS.parents[1] / "run_r15c6"
        old = {arm: v._done(folder / f"{arm}.jsonl") for arm in ("N", "G")}
    else:
        path = REPORTS / "m2_m3_r15_20261214/G/raw_responses.json"
        old = {"G": {r["question_id"]: r for r in json.loads(path.read_text())}}
    out = {}
    for label, saved in old.items():
        arm = "N" if label == "N" else "D1"
        diff = {}
        for row in rows:
            ref = saved[row["qid"]]
            ids = row["arms"][arm]["ids"]
            if ids != v._ids(ref):
                diff[row["qid"]] = "order" if sorted(ids) == sorted(v._ids(ref)) else "content"
            if group == "v3" and label == "G":
                assert [p for p, _ in row["walk"]["D"]] == [p for p, _ in ref["walk"]["passages"]]
        out[arm + "_vs_" + label] = diff
    return out


def export(group, rows, data, grades):
    for row, r in zip(rows, data, strict=True):
        fields = dict(dataset=group, qid=r["qid"], category=r["category"], cluster=r["cluster"],
                      route=r["route"], literal_count=len(row["walk"].get("L", ())))
        # Post-hoc fallback policy, using only the presence of literal name hits.
        policy = "L0" if fields["literal_count"] else "A0"
        for a in ALL:
            src = policy if a == "H" else a
            fields[a + "_x"], fields[a + "_y"] = r[src][:2]
        for a in ("N", "L0", "L1", "D0", "A1", "D1"):
            fields[a + "_correct"] = grades.get(r["qid"], {}).get(a, "")
        yield fields


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--select", action="store_true", help="Only select prompts, before generation")
    parser.add_argument("--answers", action="store_true", help="Verify the original responses and include judgments")
    parser.add_argument("--archives", action="store_true", help="Compare the earlier r15 archives")
    args = parser.parse_args()
    rows = read("v3")
    data = measure("v3", rows)
    diagnostic(data)
    if args.select:
        return
    results, grades = answer_scores() if args.answers else ({}, {})
    details = {"answers": results}
    records = []
    for group in ("v3", "gt", "dev"):
        if group != "v3":
            rows = read(group)
            data = measure(group, rows)
        records.extend(export(group, rows, data, grades if group == "v3" else {}))
        details[group] = {
            "mean_segments_chars": {a: np.mean([r[a][2:] for r in data], axis=0).tolist() for a in ARMS},
            "changed_sources": {a + "-" + b: sum(r["arms"][a]["ids"] != r["arms"][b]["ids"]
                                                  for r in rows) for a, b in PAIRS if a != "H"},
        }
        if args.archives and group != "dev":
            details[group]["archive_differences"] = check_archives(group, rows)
    with (OUT / "scores.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(records[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)
    (OUT / "summary.json").write_text(json.dumps({"scores": report(records), "details": details}, indent=2))
    print(OUT / "summary.json")


if __name__ == "__main__":
    main()
