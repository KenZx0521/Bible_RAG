"""Review the answers without arm labels, then verify the recorded hashes and summarize paired grades."""

import argparse
import csv
import hashlib
import json
import os
from collections import Counter, defaultdict
from pathlib import Path

from ragcommon import refs
from score_pairs import BUILD, OUT, ruler_for, v

HERE = Path(__file__).resolve().parent
RAW = Path(os.environ.get("R3_ANSWER_DIR", OUT / "single" / "generation"))
GRADES = HERE / "answer_grades.tsv"
ARMS = ("before", "after")


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def inputs():
    audit = json.loads((RAW / "audit.json").read_text())
    jobs = json.loads((RAW / "prompts.json").read_text())
    with (OUT / "single" / "scores.csv").open() as stream:
        scores = {r["qid"]: r for r in csv.DictReader(stream) if r["route"] == "R3"}
    assert len(audit) == 169 and audit.keys() == scores.keys()
    expected = set()
    for qid, row in audit.items():
        a, b = (row[arm]["key"] for arm in ARMS)
        assert row["group"] == scores[qid]["dataset"]
        if a != b:
            expected.update((a, b))
            assert jobs[a]["qid"] == jobs[b]["qid"] == qid
        else:
            assert row["before"]["evidence"] == row["after"]["evidence"]
    assert expected == jobs.keys()
    by_id = defaultdict(list)
    with (RAW / "answers.jsonl").open() as stream:
        for rec in map(json.loads, stream):
            key = rec["key"]
            expected.remove(key)
            assert rec["qid"] == jobs[key]["qid"] and rec["finish"] == "stop" and rec["answer"].strip()
            assert key == sha(json.dumps(jobs[key]["payload"], sort_keys=True))
            by_id[rec["qid"]].append(rec)
    assert not expected and all(len(records) == 2 for records in by_id.values())
    return by_id, audit, scores, jobs


def check_references(answer, job, grid):
    """Flag recognizable citations outside the supplied verses for individual inspection."""
    held = set()
    sources = job["sources"] + [dict(start_key=u, end_key=u) for u in job["evidence"]]
    for source in v.parse_sources(sources):
        held.update(v.keyed_slots(grid, source))
    found = refs.find_refs(answer)
    flags = [r.raw for r in found.rejected]
    for match in found.matches:
        for ref in match.refs:
            slots = set(refs.expand_slots(ref))
            if not (held & slots if ref.is_whole_chapter else slots <= held):
                flags.append(match.raw)
                break
    return list(dict.fromkeys(flags))


def review(by_id, audit, jobs, selected):
    books = {group: ruler_for(group)[0] for group in ("gt", "v3", "dev")}
    grid = v.load_verse_index(v.CONTRACTS / BUILD, BUILD)
    for k, qid in enumerate(sorted(by_id), 1):
        if selected and k not in selected:
            continue
        group = audit[qid]["group"]
        q = books[group][qid]
        question = q.question if group == "gt" else q["question"]
        points = q.expected_answer_points if group == "gt" else q["points"]
        print(k, qid, question)
        print("參考", " / ".join(points))
        for rec in sorted(by_id[qid], key=lambda r: sha("order/" + r["key"])):
            key = rec["key"]
            assert jobs[key]["question"] == question
            print(key[:12], rec["answer"])
            flags = check_references(rec["answer"], jobs[key], grid)
            if flags:
                print("需核對的引用", flags)


def summarize(by_id, audit, scores, jobs):
    with GRADES.open() as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    grades = {r["prompt_sha256"]: r for r in rows}
    assert len(grades) == len(rows) and grades.keys() == jobs.keys()
    for qid, answers in by_id.items():
        for a in answers:
            grade = grades[a["key"]]
            assert grade["qid"] == qid and grade["answer_sha256"] == sha(a["answer"])
            assert grade["grade"] in ("0", "1", "2") and grade["reason"]
            assert grade["supported"] in ("yes", "no", "na") and grade["miscite"] in ("0", "1")
    pairs = []
    for qid in sorted(by_id):
        row = audit[qid]
        keys = [row[arm]["key"] for arm in ARMS]
        before, after = [grades[k] for k in keys]
        left, right = [[s["id"] for s in jobs[k]["sources"]] for k in keys]
        assert jobs[keys[0]]["question"] == jobs[keys[1]]["question"]
        change = "same" if left == right else "order" if sorted(left) == sorted(right) else "replaced"
        ref = scores[qid]
        delta = float(ref["recall_after"]) - float(ref["recall_before"])
        pair = dict(dataset=row["group"], qid=qid, source_change=change, recall_change=round(delta, 6),
                    before_key=keys[0][:12], after_key=keys[1][:12],
                    before=int(before["grade"]), after=int(after["grade"]),
                    before_supported=before["supported"], after_supported=after["supported"],
                    before_miscite=int(before["miscite"]), after_miscite=int(after["miscite"]))
        pairs.append(pair)
    with (RAW / "paired.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(pairs[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(pairs)
    print("Sources", Counter(r["source_change"] for r in pairs))
    print("Recall gains", Counter((r["before"], r["after"]) for r in pairs if r["recall_change"] > 0))
    for group in ("gt", "v3", "dev", "all"):
        subset = [r for r in pairs if group == "all" or r["dataset"] == group]
        print(group, len(subset), "grade changes", Counter((r["before"], r["after"]) for r in subset))
        for arm in ARMS:
            print(arm, "grades", Counter(r[arm] for r in subset), "supported",
                  Counter(r[arm + "_supported"] for r in subset), "miscites",
                  sum(r[arm + "_miscite"] for r in subset))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", nargs="*", type=int, help="display all or selected 1-based pairs for review")
    args = parser.parse_args()
    by_id, audit, scores, jobs = inputs()
    if args.review is not None:
        review(by_id, audit, jobs, args.review)
    else:
        summarize(by_id, audit, scores, jobs)
