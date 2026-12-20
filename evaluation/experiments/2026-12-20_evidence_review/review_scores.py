"""Rebuild paired metrics offline. --export additionally needs the private local drafts."""
import argparse
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = Path("evaluation/results_evidence_review_20261220")


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def read(path):
    return json.loads(path.read_text())


def export(baseline, panel, reviewed):
    rows = []
    for qid in [*sorted(baseline), *panel]:
        path = qid + ".json"
        if qid in baseline:
            r = read(OUT / "d1" / path)
            initial, final, audit = r["draft"], r["answer"], r["audit"]
            assert sha(initial) == baseline[qid]["answer_sha256"]
            group = "D1"
            old = baseline[qid]["right"] + baseline[qid]["cite"]
            before_calls = int(baseline[qid]["calls"])
            inputs = r["sources"]
        else:
            a, b = (read(OUT / arm / path) for arm in ("base", "candidate"))
            assert a["question"] == b["question"] == panel[qid][2]
            inputs = [(s["id"], s["context"]) for s in a["sources"]]
            assert inputs == [(s["id"], s["context"]) for s in b["sources"]]
            initial, final = a["answer"], b["answer"]
            audit = b["retrieval_stats"]["evidence_review"]
            group, old = "panel", reviewed[qid]
            before_calls = len(a["calls"])
            assert b["calls"][:before_calls] == a["calls"]
            assert len(b["calls"]) == before_calls + audit["calls"]
            assert initial == final, "Grade new panel rewrites separately before export"
        assert sha(initial) == audit.get("draft_sha", sha(final))
        assert (initial != final) == (audit["status"] == "corrected")
        rows.append(dict(group=group, qid=qid, before=old, after=old if initial == final else reviewed[qid],
                         method=audit.get("method", ""), status=audit["status"], calls=before_calls,
                         extra=audit["calls"], units="|".join(audit.get("units", [])),
                         before_sha=sha(initial), after_sha=sha(final), input_sha=sha(json.dumps(inputs))))
    with (HERE / "results.csv").open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def summarize(rows):
    def grades(column):
        values = [r[column] for r in rows]
        return dict(correct=sum(v.startswith("1") for v in values), supported=values.count("1S"),
                    error=sum(v.endswith("E") for v in values), missing=sum(v.endswith("N") for v in values))

    return dict(n=len(rows), before=grades("before"), after=grades("after"),
                gains=sum(r["before"][0] < r["after"][0] for r in rows),
                losses=sum(r["before"][0] > r["after"][0] for r in rows),
                calls=sum(int(r["calls"]) for r in rows), extra=sum(int(r["extra"]) for r in rows),
                statuses=Counter(r["status"] for r in rows))


def main(export_files):
    baseline = {r["qid"]: r for r in csv.DictReader((HERE.parent / "2026-12-19_revision/scores.csv").open())
                if r["run"] == "v3" and r["arm"] == "D1"}
    panel = {p[0]: p for p in read(HERE / "panel.json")}
    reviewed = {r["qid"]: r["grade"] for r in csv.DictReader((HERE / "review.tsv").open(), delimiter="\t")}
    assert len(baseline) == 154 and len(panel) == 16
    if export_files:
        export(baseline, panel, reviewed)
    rows = list(csv.DictReader((HERE / "results.csv").open()))
    assert len(rows) == 170 and {r["qid"] for r in rows} == baseline.keys() | panel.keys()
    for r in rows:
        qid = r["qid"]
        changed = r["before_sha"] != r["after_sha"]
        assert changed == (r["status"] == "corrected")
        assert r["group"] == ("D1" if qid in baseline else "panel")
        assert r["after"] == (reviewed[qid] if changed else r["before"])
        if qid in baseline:
            x = baseline[qid]
            assert r["before_sha"] == x["answer_sha256"] and r["before"] == x["right"] + x["cite"]
        else:
            assert r["before"] == reviewed[qid]
    report = {name: summarize([r for r in rows if r["group"] == name]) for name in ("D1", "panel")}
    for method in ("entity", "parts"):
        branch = {"identity", "parent_profiles", "lineage", "parent"} if method == "entity" else {"parts"}
        subset = [r if r["method"] in branch else dict(r, after=r["before"], status="off", extra=0)
                  for r in rows if r["group"] == "D1"]
        report[method] = summarize(subset)
    output = json.dumps(report, sort_keys=True, indent=2) + "\n"
    target = HERE / "summary.json"
    if export_files:
        target.write_text(output)
    assert target.read_text() == output, "Mismatched paired results"
    for name, data in report.items():
        print(name, data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--export", action="store_true")
    main(parser.parse_args().export)
