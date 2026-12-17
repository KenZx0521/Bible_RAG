"""Verify the frozen scripts, all prompts, answers and masked grades, then score by question."""
import csv
import hashlib
import json
from collections import Counter
from statistics import mean

from fresh import manifest
from generate import OPTIONS, build_messages
from reader import HERE, ROOT, build_context, contexts, digest, load, read_questions
from routing import paired

ARMS = ("plain", "original", "quotes", "rows", "full")


def summarize(rows):
    totals = {k: sum(r[k] for r in rows) for k in ARMS}
    tokens = {k: round(mean(r[k + "_tokens"] for r in rows), 1) for k in ARMS}
    contrasts = {k + "-" + b: paired(rows, k, b, rows[0]["dataset"] == "v3")
                 for k, b in [("original", "plain"), ("quotes", "plain"), ("rows", "quotes"),
                              ("full", "rows"), ("full", "quotes"), ("full", "original"), ("full", "plain")]}
    return dict(n=len(rows), groups=len({r["group"] for r in rows}), totals=totals,
                mean_prompt_tokens=tokens, contrasts=contrasts)


def score(name, labels, clusters):
    q = read_questions(name)
    src = contexts(name)
    d = ROOT / (name + "_generation")
    keys = json.loads((d / "arm_keys.json").read_text())
    assert set(keys) == {k for k in q if name == "fresh" or k.startswith("V3_KIN_")}
    answers = load(d / "answers.jsonl")
    records = {r["key"]: r for r in answers}
    assert len(answers) == len(records)
    assert set(records) == {s for m in keys.values() for s in m.values()}
    cards = json.loads((ROOT / (name + "_cards.json")).read_text())
    assert cards.keys() == q.keys()
    readings = {r["qid"]: r["finish"] for r in load(ROOT / (name + "_readings.jsonl"))}
    print(name, "reader", Counter(readings.values()), "outside population with cards",
          [k for k, c in cards.items() if c["full"] and k not in keys])
    rows = []
    for k, mapping in sorted(keys.items()):
        card = cards[k]
        group = clusters[k] if name == "v3" else k[:-1]
        r = dict(dataset=name, qid=k, group=group, reader=readings.get(k, "skip"),
                 old_status=card["old_status"], status=card["status"], kinds=card.get("kinds", ""))
        for field in ("old_names", "names", "ids", "units", "terms"):
            r[field] = "|".join(card.get(field, []))
        assert set(mapping) == set(ARMS)
        for arm in ARMS:
            signature = mapping[arm]
            block = "" if arm == "plain" else card[arm]
            messages = build_messages(q[k], build_context(src[k]), block)
            assert digest({**OPTIONS, "messages": messages}) == signature
            assert (signature == mapping["plain"]) == (not block)
            raw, grade = records[signature], labels[signature]
            assert k == raw["qid"] == grade["qid"] and raw["finish"] == "stop"
            assert hashlib.sha256(raw["answer"].encode()).hexdigest() == grade["answer_sha256"]
            assert grade["correct"] in ("0", "1")
            r[arm] = int(grade["correct"])
            r[arm + "_tokens"] = raw["usage"]["prompt_tokens"]
            r[arm + "_key"] = signature[:12]
        print(k, r["reader"], r["old_status"], r["status"],
              "".join(str(r[a]) for a in ARMS), r["names"])
        rows.append(r)
    return rows, set(records)


def main():
    assert manifest() == json.loads((ROOT / "frozen.json").read_text())
    with (HERE / "judgments.tsv").open() as f:
        grades = list(csv.DictReader(f, delimiter="\t"))
    labels = {r["prompt_sha256"]: r for r in grades}
    assert len(grades) == len(labels) == len({k[:12] for k in labels})
    with (HERE.parent / "2026-12-17_kg_ablation/scores.csv").open() as f:
        clusters = {r["qid"]: r["cluster"] for r in csv.DictReader(f) if r["dataset"] == "v3"}
    all_rows, summary, used = [], {}, set()
    for name in ("v3", "fresh"):
        rows, signatures = score(name, labels, clusters)
        summary[name] = summarize(rows)
        print(name, json.dumps(summary[name]))
        all_rows.extend(rows)
        used.update(signatures)
    assert used == labels.keys()
    with (ROOT / "scores.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(all_rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(all_rows)
    (ROOT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
