"""Materialize proof answers and verify raw generation keys, grades and paired comparisons."""
import csv
import hashlib
import json
import sys

from anchors import BASE, HERE, OUT, SETS, data, load
from batch_check import prepare
from evidence import inputs
from links import LinkedGraph
from resolve import Resolver
from transfer import freeze
from verified import verify

PREV = HERE.parent / "2026-12-17_kin_evidence"


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def table(path):
    with path.open() as f:
        return {r["qid"]: r for r in csv.DictReader(f)}


def inspect():
    assert freeze() == json.loads((OUT / "freeze.json").read_text())
    solver = Resolver(LinkedGraph(*inputs()))
    jobs, records = prepare(solver)
    assert json.dumps(records, ensure_ascii=False, sort_keys=True) == (OUT / "records.json").read_text()
    checked = {}
    for name in SETS:
        for k, q, src, _, _ in data(name):
            if k in records:
                r = records[k]
                check = verify(solver, q, src, r["reading"], r["card"])
                checked[k] = check
    (OUT / "checked.json").write_text(json.dumps(checked, ensure_ascii=False, indent=2))
    results = {}
    for i in (1, 2):
        gen = load(OUT / f"round{i}/answers.jsonl")
        assert {r["key"] for r in gen} == jobs.keys() and len(gen) == len(jobs)
        for r in gen:
            assert r["finish"] == "stop" and jobs[r["key"]][0] == r["qid"]
            results[r["qid"], i] = r["answer"]
    unique = {(k, sha(text)): text for (k, _), text in results.items()}
    unique.update({(k, sha(c["answer"])): c["answer"] for k, c in checked.items() if c["answer"]})
    review = [dict(qid=k, answer_sha256=h, answer=text) for (k, h), text in sorted(unique.items(), key=lambda x: x[0][1])]
    (OUT / "review.json").write_text(json.dumps(review, ensure_ascii=False, indent=2))
    print("New distinct responses", len(unique))
    return records, results, checked, unique


def score(records, raw, checked, unique):
    with (HERE / "judgments.tsv").open() as f:
        grades = {(r["qid"], r["answer_sha256"]): r["correct"] for r in csv.DictReader(f, delimiter="\t")}
    assert unique.keys() == grades.keys() and set(grades.values()) <= {"0", "1"}
    old = table(PREV / "repeat_scores.csv")
    assert old == table(BASE / "repeat_scores.csv") and old.keys() == records.keys()
    prior = table(PREV / "scores.csv")
    rows = []
    for k, base in old.items():
        c, r = checked[k], records[k]
        assert prior[k]["full_key"] == r["base_key"][:12] and prior[k]["status"] == r["old_status"]
        item = {x: base[x] for x in ("dataset", "qid", "group")}
        card = r["card"]
        item.update(before=r["old_status"], after=card["status"], changed=int(r["base_key"] != r["key"]),
                    base_key=r["base_key"][:12], key=r["key"][:12], direct=int(bool(c["answer"])),
                    reason=c["reason"], units="|".join(c.get("units", [])),
                    proof_sha=sha(c["answer"])[:12] if c["answer"] else "")
        for i, suffix in enumerate(("", "2"), 1):
            initial = base["full" + suffix]
            assert item["changed"] == int((k, i) in raw)
            digest = sha(raw[k, i]) if item["changed"] else ""
            linked = grades[k, digest] if digest else initial
            item["linked_sha" + suffix] = digest[:12]
            item["baseline" + suffix] = initial
            item["linked" + suffix] = linked
            item["checked" + suffix] = grades[k, sha(c["answer"])] if c["answer"] else linked
        rows.append(item)
    with (OUT / "scores.csv").open("w") as f:
        writer = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    result = inspect()
    if sys.argv[1:] != ["inspect"]:
        score(*result)
