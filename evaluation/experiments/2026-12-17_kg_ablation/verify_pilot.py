"""Verify hashes before applying the saved pilot ratings. Report both strict and partial outcomes."""
import csv
import hashlib
import json
import os
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEST = Path(os.getenv("ABLATION_DIR", "evaluation/results_kg_ablation_20261217")) / "pilot"
ARMS = ("plain", "rows", "infer", "quotes", "both", "full")


def main():
    mapping = json.loads((DEST / "arm_keys.json").read_text())
    with (HERE / "kin_judgments.tsv").open() as f:
        scores = {r["prompt_sha256"]: r for r in csv.DictReader(f, delimiter="\t")}
    with (HERE / "judgments.tsv").open() as f:
        for r in csv.DictReader(f, delimiter="\t"):
            if r["prompt_sha256"] in scores:
                assert scores[r["prompt_sha256"]]["correct"] == r["correct"]
    answers = {}
    for line in (DEST / "answers.jsonl").read_text().splitlines():
        r = json.loads(line)
        key = r["key"]
        assert key not in answers and r["finish"] == "stop"
        assert scores[key]["qid"] == r["qid"]
        assert scores[key]["answer_sha256"] == hashlib.sha256(r["answer"].encode()).hexdigest()
        answers[key] = r["usage"]["prompt_tokens"]
    assert answers.keys() == scores.keys() == {key for row in mapping.values() for key in row.values()}
    assert len(mapping) == 14 and len(answers) == 82
    rows = []
    for qid, row in sorted(mapping.items()):
        for a in ARMS:
            k = row[a]
            assert qid == scores[k]["qid"]
            s, p = int(scores[k]["correct"]), int(scores[k]["partial_or_better"])
            assert 0 <= s <= p <= 1
            rows.append(dict(qid=qid, arm=a, correct=s, partial_or_better=p,
                             prompt_tokens=answers[k], prompt_sha256=k))
    with (DEST / "scores.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    for a in ARMS:
        group = [r for r in rows if r["arm"] == a]
        print(a, "correct", [r["qid"] for r in group if r["correct"]],
              "at least partial", sum(r["partial_or_better"] for r in group),
              "tokens", round(sum(r["prompt_tokens"] for r in group) / len(group), 1))


if __name__ == "__main__":
    main()
