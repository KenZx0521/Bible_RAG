"""Validate both post hoc comparisons against the original prompts, logs and grades."""
import csv
import hashlib
import json

from direction import prepare
from reader import HERE, ROOT, load
from replay import prepare as replay
from routing import paired


def main():
    tasks, all_answers, index = prepare()
    more_tasks, _, archived = replay()
    for name, jobs, mapping in [("direction", tasks, index), ("replay", more_tasks, archived)]:
        folder = ROOT / name
        assert mapping == json.loads((folder / "arm_keys.json").read_text())
        new = load(folder / "answers.jsonl")
        assert {r["key"] for r in new} == set(jobs)
        all_answers.update({r["key"]: r for r in new})
    labels = {}
    for path in ("judgments.tsv", "direction_judgments.tsv", "replay_judgments.tsv"):
        with (HERE / path).open() as f:
            for r in csv.DictReader(f, delimiter="\t"):
                key = r["prompt_sha256"]
                record = all_answers[key]
                assert record["finish"] == "stop" and record["qid"] == r["qid"]
                assert hashlib.sha256(record["answer"].encode()).hexdigest() == r["answer_sha256"]
                assert key not in labels and r["correct"] in ("0", "1")
                labels[key] = int(r["correct"])
    assert labels.keys() == all_answers.keys()
    with (ROOT / "scores.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert index.keys() == {r["qid"] for r in rows}
    out = []
    for r in rows:
        k = r["qid"]
        result = dict(dataset=r["dataset"], qid=k, group=r["group"], plain=int(r["plain"]))
        for arm, item in archived.get(k, {}).items():
            key = item["key"]
            assert all_answers[key]["qid"] == k
            result[arm] = labels[key]
            result[arm + "_key"] = key[:12]
            result[arm + "_active"] = int(item["active"])
            result[arm + "_same_order"] = int(item["same_order"])
        for graph, base in [("original", "original"), ("enriched", "full")]:
            item = index[k][graph]
            key = item["key"]
            assert all_answers[key]["qid"] == k
            result[base] = int(r[base])
            result[base + "_auto"] = labels[key]
            result[base + "_auto_key"] = key[:12]
            result[base + "_status"] = item["status"]
            result[base + "_ids"] = "|".join(item["ids"])
            result[base + "_terms"] = "|".join(item["terms"])
        out.append(result)
    for name in ("v3", "fresh"):
        subset = [r for r in out if r["dataset"] == name]
        for arm in ("original", "full"):
            auto = arm + "_auto"
            print(name, arm, sum(r[arm] for r in subset), "=>", sum(r[auto] for r in subset),
                  "wins", [r["qid"] for r in subset if r[auto] > r[arm]],
                  "losses", [r["qid"] for r in subset if r[auto] < r[arm]])
    for arm in ("G", "G2"):
        subset = [r for r in out if r["dataset"] == "v3"]
        print(arm, sum(r[arm] for r in subset), "full minus replay", paired(subset, "full", arm, True))
        print("changed order", [r["qid"] for r in subset if not r[arm + "_same_order"]])
    with (ROOT / "extra_scores.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(out[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(out)


if __name__ == "__main__":
    main()
