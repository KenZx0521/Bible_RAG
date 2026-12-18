"""Check the matched prompts, review without retrieval labels, then report changes in each retrieval arm."""

import argparse
import csv
import json
from collections import Counter, defaultdict

import answer_scores as base

RAW = base.RAW / "evidence"


def load(path):
    return json.loads(path.read_text())


def inputs():
    _, audit, _, old = base.inputs()
    jobs, mapping = load(RAW / "prompts.json"), load(RAW / "keys.json")
    assert old.keys() == mapping.keys() and jobs.keys() == set(mapping.values()) and len(jobs) == 38
    assert load(base.RAW / "model.json") == load(RAW / "model.json")
    for key, new in mapping.items():
        before, after = old[key], jobs[new]
        assert {k: v for k, v in before.items() if k != "payload"} == {
            k: v for k, v in after.items() if k != "payload"}
        assert base.sha(json.dumps(after["payload"], sort_keys=True)) == new
        assert {k: v for k, v in before["payload"].items() if k != "messages"} == {
            k: v for k, v in after["payload"].items() if k != "messages"}
    by_id = defaultdict(list)
    expected = set(jobs)
    for rec in map(json.loads, (RAW / "answers.jsonl").read_text().splitlines()):
        expected.remove(rec["key"])
        assert rec["qid"] == jobs[rec["key"]]["qid"] and rec["answer"].strip() and rec["finish"] == "stop"
        by_id[rec["qid"]].append(rec)
    assert not expected
    return by_id, audit, jobs, mapping


def grades(path):
    with path.open() as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    result = {r["prompt_sha256"]: r for r in rows}
    assert len(rows) == len(result) == 38
    return result


def compare(by_id, audit, jobs, mapping):
    prior, trial = grades(base.GRADES), grades(base.HERE / "evidence_grades.tsv")
    assert trial.keys() == jobs.keys() and prior.keys() == mapping.keys()
    original = {r["key"]: r for r in map(json.loads, (base.RAW / "answers.jsonl").read_text().splitlines())}
    answers = {r["key"]: r for records in by_id.values() for r in records}
    pairs = []
    for arm in base.ARMS:
        for qid in sorted(by_id):
            old = audit[qid][arm]["key"]
            new = mapping[old]
            a, b = prior[old], trial[new]
            for row, rec in ((a, original[old]), (b, answers[new])):
                assert row["qid"] == qid and row["answer_sha256"] == base.sha(rec["answer"])
                assert row["grade"] in ("0", "1", "2") and row["reason"] and row["miscite"] in ("0", "1")
            pairs.append(dict(dataset=audit[qid]["group"], qid=qid, person_pair=int(arm == "after"),
                              original_key=old[:12], evidence_key=new[:12], original=int(a["grade"]),
                              evidence=int(b["grade"]), original_miscite=int(a["miscite"]),
                              evidence_miscite=int(b["miscite"])))
    with (RAW / "paired.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(pairs[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(pairs)
    for arm in (0, 1):
        selected = [p for p in pairs if p["person_pair"] == arm]
        print("person_pair", arm, Counter((p["original"], p["evidence"]) for p in selected))
        for name in ("original", "evidence"):
            print(name, Counter(p[name] for p in selected), "miscites", sum(p[name + "_miscite"] for p in selected))
    return pairs


def verify_repeats(pairs):
    """Only the initially improved inputs were repeated, so report them separately."""
    with (base.HERE / "evidence_repeats.tsv").open() as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    gains = [p for p in pairs if p["evidence"] > p["original"]]
    expected = {(str(n), mode, p[mode + "_key"]): p["qid"]
                for p in gains for n in (1, 2) for mode in ("original", "evidence")}
    assert len(rows) == len(expected) == 4 * len(gains)
    grades = {}
    for r in rows:
        key = (r["round"], r["mode"], r["prompt_sha256"][:12])
        assert expected.pop(key) == r["qid"] and r["grade"] in ("0", "1", "2")
        grades[key] = r
    for n in ("1", "2"):
        for mode in ("original", "evidence"):
            path = RAW / f"repeat_{n}" / mode
            assert load(path / "model.json") == load(RAW / "model.json")
            source = load((base.RAW if mode == "original" else RAW) / "prompts.json")
            pending = {p[mode + "_key"] for p in gains}
            for rec in map(json.loads, (path / "answers.jsonl").read_text().splitlines()):
                prefix = rec["key"][:12]
                pending.remove(prefix)
                grade = grades[n, mode, prefix]
                assert rec["finish"] == "stop" and rec["qid"] == grade["qid"]
                assert rec["key"] == grade["prompt_sha256"] and rec["key"] in source
                assert base.sha(rec["answer"]) == grade["answer_sha256"]
            assert not pending
    for p in gains:
        scores = ["→".join(str(p[m]) for m in ("original", "evidence"))]
        for n in ("1", "2"):
            scores.append("→".join(grades[n, m, p[m + "_key"]]["grade"] for m in ("original", "evidence")))
        print(p["qid"], "person_pair", p["person_pair"], *scores)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", nargs="*", type=int)
    parser.add_argument("--repeats", action="store_true")
    args = parser.parse_args()
    by_id, audit, jobs, mapping = inputs()
    if args.review is not None:
        base.review(by_id, audit, jobs, args.review)
    else:
        pairs = compare(by_id, audit, jobs, mapping)
        if args.repeats:
            verify_repeats(pairs)
