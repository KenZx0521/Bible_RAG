"""Reproduce prompts, verify hashes and summarize paired answers including fallback."""
import csv
import hashlib
import json
from collections import Counter, defaultdict
from statistics import mean

from kin_check import audit
from reader import load
from routing import paired
from run import ARMS, HERE, OUT, compile_graphs, manifest, prepare


def write(name, rows, delim=","):
    with (OUT / name).open("w", newline="") as f:
        # Keep trailing empty TSV fields intact in editors that trim whitespace.
        writer = csv.DictWriter(f, fieldnames=rows[0], delimiter=delim, lineterminator="\n",
                                quoting=csv.QUOTE_ALL if delim == "\t" else csv.QUOTE_MINIMAL)
        writer.writeheader()
        writer.writerows(rows)


def read(path, delimiter=","):
    with path.open() as f:
        return list(csv.DictReader(f, delimiter=delimiter))


def structural(solvers):
    patterns = (HERE.parent / "2026-12-17_kg_ablation/kin_patterns.txt").read_text().splitlines()
    report = []
    for arm in ("original", "full"):
        g = solvers[arm].g
        view = defaultdict(dict)
        for e in g.edges.values():
            rel = {"P": ">", "B": "~", "S": "="}[e.op]
            view[rel][e.a, e.b] = ",".join(e.units)
            if rel != ">":
                view[rel][e.b, e.a] = ",".join(e.units)
        for p in g.people:
            for q, es in g.siblings(p).items():
                view["~"].setdefault((p, q), "+".join(e.units[0] for e in es))
        for line in patterns:
            qid, *template = line.split()
            status, note, ids, units = (("skip", template[1], "", "") if template[0] == "-"
                                        else audit(g.people, view, template))
            report.append(dict(arm=arm, qid=qid, status=status, note=note, ids=ids, evidence=units))
        print(arm, "structural", Counter(row["status"] for row in report if row["arm"] == arm))
    write("structural.tsv", report, "\t")


def main():
    assert manifest() == json.loads((OUT / "freeze.json").read_text())
    old = HERE.parent / "2026-12-17_kin_auto"
    grades = {}
    for path in [old / f for f in ("judgments.tsv", "replay_judgments.tsv", "direction_judgments.tsv")] + [HERE / "judgments.tsv"]:
        for r in read(path, "\t"):
            assert r["prompt_sha256"] not in grades
            grades[r["prompt_sha256"]] = r
    solvers = compile_graphs()
    structural(solvers)
    g = solvers["full"].g
    assert json.loads((OUT / "changes.json").read_text()) == g.changes
    assert json.loads((OUT / "roles.json").read_text()) == {p: [g.name(p), g.sex[p], list(g.proof[p])] for p in g.sex}
    clusters = {r["qid"]: r["group"] for r in read(old / "scores.csv")}
    rows, summary, keys = [], {}, set()
    for name in ("v3", "fresh", "challenge"):
        jobs, cached, detail = prepare(name, solvers)
        d = OUT / name
        assert json.loads(json.dumps(detail)) == json.loads((d / "details.json").read_text())
        records = load(d / "answers.jsonl") if jobs else []
        assert len(jobs) == len(records) and jobs.keys() == {r["key"] for r in records}
        cached.update({r["key"]: r for r in records})
        sub = []
        for qid, item in sorted(detail.items()):
            if not item["keys"]:
                continue
            card = item["cards"]["full"]
            row = dict(dataset=name, qid=qid, group=clusters.get(qid, qid[:-1]),
                       status=card["status"], original_status=item["cards"]["original"]["status"])
            for field in ("names", "ids", "units", "terms"):
                row[field] = "|".join(card.get(field, []))
            for arm in ARMS:
                key = item["keys"][arm]
                raw, grade = cached[key], grades[key]
                assert raw["qid"] == grade["qid"] == qid and raw["finish"] == "stop"
                assert hashlib.sha256(raw["answer"].encode()).hexdigest() == grade["answer_sha256"]
                assert grade["correct"] in ("0", "1")
                keys.add(key)
                row[arm] = int(grade["correct"])
                row[arm + "_key"] = key[:12]
                row[arm + "_tokens"] = raw["usage"]["prompt_tokens"]
            assert bool(card["full"]) == (row["plain_key"] != row["full_key"])
            sub.append(row)
            print(qid, "".join(str(row[k]) for k in ARMS), row["status"], row["names"])
        assert len(sub) == (35 if name == "v3" else len(detail))
        totals = {k: sum(r[k] for r in sub) for k in ARMS}
        summary[name] = dict(n=len(sub), groups=len({r["group"] for r in sub}), totals=totals,
                             status=dict(Counter(r["status"] for r in sub)),
                             outside=[k for k, r in detail.items() if not r["keys"] and r["cards"]["full"]["full"]],
                             prompt_tokens={k: round(mean(r[k + "_tokens"] for r in sub), 1) for k in ARMS},
                             contrasts={"full-" + k: paired(sub, "full", k, name == "v3") for k in ARMS[:-1]})
        print(name, summary[name])
        rows.extend(sub)
    assert len(keys) == len({k[:12] for k in keys})
    assert {r["prompt_sha256"] for r in read(HERE / "judgments.tsv", "\t")} <= keys
    print("verified", len(keys), "different responses")
    write("scores.csv", rows)
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
