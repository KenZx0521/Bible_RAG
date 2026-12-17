"""Check each changed request and response. Inherit unchanged grades from the checked run."""
import csv
import hashlib
import json

from batch import OUT, HERE, BASE, replay, save, load
from probe import freeze
from steps_only import steps


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def main():
    assert freeze() == json.loads((OUT / "freeze.json").read_text())
    records, jobs, other = replay()
    save("records.json", records)
    save("other.json", other)
    with (BASE / "scores.csv").open() as f:
        prev = {r["qid"]: r for r in csv.DictReader(f)}
    assert prev.keys() == records.keys()
    middle, mapping = steps(records, jobs)
    save("steps.json", mapping)
    jobs.update(middle)
    save("role_paths.json", {k: {**{key: val for key, val in r["event"].items() if key not in ("quotes", "full")},
                                "steps": mapping[k]["facts"]} for k, r in records.items() if r["event"]})
    with (HERE / "judgments.tsv").open() as f:
        grades = {(r["qid"], r["answer_sha256"]): r["correct"] for r in csv.DictReader(f, delimiter="\t")}
    with (HERE / "steps_judgments.tsv").open() as f:
        for r in csv.DictReader(f, delimiter="\t"):
            key = r["qid"], r["answer_sha256"]
            assert grades.setdefault(key, r["correct"]) == r["correct"]
    raw, used = {}, set()
    for i in (1, 2):
        items = load(OUT / f"round{i}/answers.jsonl")
        items += load(OUT / f"steps{i}/answers.jsonl")
        assert {r["key"] for r in items} == jobs.keys() and len(items) == len(jobs)
        for r in items:
            assert r["finish"] == "stop" and jobs[r["key"]][0] == r["qid"]
            raw[i, r["key"]] = r

    def grade(row, col, k, text):
        key = k, sha(text)
        used.add(key)
        row[col + "_sha"] = key[1][:12]
        return grades[key]

    rows = []
    for k, old in prev.items():
        item = records[k]
        assert item["prior_status"] == old["after"] and item["prior_key"][:12] == old["key"]
        event = item["event"] or {}
        row = {key: old[key] for key in ("qid", "dataset", "group")}
        row.update(before=old["after"], kind=event.get("kind", ""), path=event.get("code", ""),
                   units="|".join(event.get("units", ())), outside="|".join(event.get("outside", ())))
        row["event_sha"] = ""
        direct = grade(row, "event", k, event["answer"]) if event else None
        for i, suffix in enumerate(("", "2"), 1):
            base = old["checked" + suffix]
            row["prior"+suffix] = base
            for arm in ("quotes", "steps", "full"):
                col = arm + suffix
                row[col+"_sha"] = row[col+"_key"] = row[col+"_tokens"] = ""
                row[col] = base
                if event:
                    key = mapping[k]["key"] if arm == "steps" else item["prompts"][arm]
                    r = raw[i, key]
                    row[col+"_key"] = key[:12]
                    row[col+"_tokens"] = r["usage"]["prompt_tokens"]
                    row[col] = grade(row, col, k, r["answer"])
            row["event"+suffix] = direct if event else base
        rows.append(row)
    assert used == grades.keys()
    with (OUT / "scores.csv").open("w") as f:
        writer = csv.DictWriter(f, rows[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    if (OUT / "probes.jsonl").exists():
        with (HERE / "probe_scores.tsv").open() as f:
            samples = list(csv.DictReader(f, delimiter="\t"))
        for sample, r in zip(samples, load(OUT / "probes.jsonl"), strict=True):
            assert sample["question"] == r["question"] and r["baseline"] == r["answer"]
            assert sample["method"] == r["method"] and sample["sha256"] == sha(r["answer"])


if __name__ == "__main__":
    main()
