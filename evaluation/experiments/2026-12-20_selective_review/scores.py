"""Check the paired scores without private data. --export also audits private logs."""
import argparse
import csv
import hashlib
import json
from collections import Counter
from math import comb
from pathlib import Path

HERE = Path(__file__).resolve().parent
P0 = HERE.parent / "2026-12-20_evidence_review"
OUT = Path("evaluation/results_selective_review_20261220")
PREVIOUS = Path("evaluation/results_evidence_review_20261220")


def read(path):
    return json.loads(path.read_text())


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def indexed(path):
    with path.open() as f:
        rows = list(csv.DictReader(f, delimiter="\t" if path.suffix == ".tsv" else ","))
    result = {r["qid"]: r for r in rows}
    assert len(result) == len(rows)
    return result


def export():
    previous = indexed(P0 / "results.csv")
    grades = indexed(HERE / "review.tsv")
    panel = {r[0]: r for r in read(P0 / "panel.json") + read(HERE / "panel.json")}
    results = []
    for key in sorted(previous.keys() | panel.keys()):
        file = key + ".json"
        if key in panel:
            group = key[0]
            a, b = [read(OUT / arm / file) for arm in ("base", "candidate")]
            assert a["question"] == b["question"] == panel[key][2]
            inputs = [(s["id"], s["context"]) for s in a["sources"]]
            assert inputs == [(s["id"], s["context"]) for s in b["sources"]]
            x, y = [r["retrieval_stats"].get("evidence_review", {}) for r in (a, b)]
            assert a["calls"][:len(b["calls"])] == b["calls"]
            calls = len(a["calls"]) - x.get("calls", 0)
            assert len(b["calls"]) == calls + y.get("calls", 0)
        else:
            group = "D1"
            a, b = [read(folder / "d1" / file) for folder in (PREVIOUS, OUT)]
            assert a["draft"] == b["draft"] and a["sources"] == b["sources"]
            inputs = a["sources"]
            calls = int(previous[key]["calls"])
            x, y = a["audit"], b["audit"]
        draft = x.get("draft_sha", digest(a["answer"]))
        assert draft == y.get("draft_sha", digest(b["answer"]))
        grade = grades.get(key, {})
        before = previous[key]["after"] if key in previous else grade["before"]
        results.append(dict(group=group, qid=key, before=before, after=grade.get("after", before),
                            initial_calls=calls, before_extra=x.get("calls", 0), after_extra=y.get("calls", 0),
                            method=y.get("method", ""), status=y.get("status", "direct"),
                            units="|".join(y.get("units", [])), draft_sha=draft,
                            before_sha=digest(a["answer"]), after_sha=digest(b["answer"]),
                            input_sha=digest(json.dumps(inputs))))
    with (HERE / "results.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(results)


def summarize(rows):
    def scores(arm):
        g = [r[arm] for r in rows]
        return dict(correct=sum(x[0] == "1" for x in g), supported=g.count("1S"),
                    errors=sum(x[1] == "E" for x in g),
                    calls=sum(int(r["initial_calls"]) + int(r[arm + "_extra"]) for r in rows),
                    review_calls=sum(int(r[arm + "_extra"]) for r in rows))
    gains = sum(r["before"][0] < r["after"][0] for r in rows)
    losses = sum(r["before"][0] > r["after"][0] for r in rows)
    n = gains + losses
    p = min(1, 2 * sum(comb(n, i) for i in range(min(gains, losses) + 1)) / 2**n) if n else None
    screened = [r for r in rows if r["method"] == "citation_screen"]
    return dict(n=len(rows), before=scores("before"), after=scores("after"),
                changed=[r["qid"] for r in rows if r["before_sha"] != r["after_sha"]],
                gains=gains, losses=losses, exact_p=p, screened=len(screened),
                screened_incorrect=sum(r["after"][0] == "0" for r in screened),
                statuses=Counter(r["status"] for r in rows))


def check():
    previous = indexed(P0 / "results.csv")
    grades = indexed(HERE / "review.tsv")
    rows = indexed(HERE / "results.csv")
    panel = {r[0]: r[1] for r in read(HERE / "panel.json")}
    assert rows.keys() == previous.keys() | panel.keys() and len(rows) == 200
    assert Counter(panel.values()) == {"identity": 12, "parts": 12, "control": 6}
    assert grades.keys() == panel.keys() | {k for k in previous if rows[k]["after_sha"] != rows[k]["before_sha"]}
    for k, r in rows.items():
        assert r["group"] == ("Q" if k in panel else "P" if k.startswith("P") else "D1")
        assert 0 <= int(r["after_extra"]) <= int(r["before_extra"]) <= 2
        if k in previous:
            old = previous[k]
            assert r["before"] == old["after"] and r["before_sha"] == old["after_sha"]
            assert r["initial_calls"] == old["calls"] and r["before_extra"] == old["extra"]
            assert r["input_sha"] == old["input_sha"] and r["draft_sha"] == old["before_sha"]
        if k in grades:
            assert all(r[arm] == grades[k][arm] for arm in ("before", "after"))
        assert all(len(r[arm]) == 2 and r[arm][0] in "01" and r[arm][1] in "SEN" for arm in ("before", "after"))
        assert (r["draft_sha"] != r["after_sha"]) == (r["status"] == "corrected")
        if r["before_sha"] == r["after_sha"]:
            assert r["before"] == r["after"]
        if r["method"] == "citation_screen":
            assert r["after_extra"] == "0" and r["status"] == "skipped"
    groups = {name: summarize([r for r in rows.values() if r["group"] == name]) for name in ("D1", "P", "Q")}
    assert [g["n"] for g in groups.values()] == [154, 16, 30]
    groups["Q_by_type"] = {name: summarize([rows[k] for k in panel if panel[k] == name])
                           for name in ("identity", "parts", "control")}
    return groups


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--export", action="store_true")
    args = parser.parse_args()
    if args.export:
        export()
    groups = check()
    if args.export:
        (HERE / "summary.json").write_text(json.dumps(groups, indent=2, sort_keys=True) + "\n")
    assert groups == read(HERE / "summary.json")
    for name, result in groups.items():
        if name != "Q_by_type":
            print(name, result)
