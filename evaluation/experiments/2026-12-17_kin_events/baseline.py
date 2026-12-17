"""Portable thesis baseline. Join paired grades by question, never by row order."""
import argparse
import csv
import hashlib
import io
import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
EVIDENCE = ROOT / "2026-12-17_kin_evidence"
CHECKED = ROOT / "2026-12-17_kin_checked"
STAGES = ("plain", "evidence", "linked", "checked", "quotes", "steps", "full", "event")


def table(file):
    with file.open(encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    by_id = {r["qid"]: r for r in rows}
    if len(rows) != len(by_id):
        raise ValueError(f"Duplicate question in {file}")
    return by_id


def verify_method():
    for name, expected in json.loads((HERE / "freeze.json").read_text()).items():
        if "/" in name:
            path = ROOT / name
        elif name == "kin_evidence.py":
            path = ROOT.parents[1] / "ragdata/src/ragdata/kg" / name
        elif name in ("family.py", "reader.py", "solve.py"):
            path = ROOT / "2026-12-17_kin_auto" / name
        elif name == "generate.py":
            path = ROOT / "2026-12-17_kg_ablation" / name
        else:
            path = EVIDENCE / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Method differs from freeze.json in {path}")


def joined():
    graph = table(EVIDENCE / "repeat_scores.csv")
    checked = table(CHECKED / "scores.csv")
    final = table(HERE / "scores.csv")
    if graph.keys() != checked.keys() or graph.keys() != final.keys():
        raise ValueError("The three experiment sets differ")
    for k, g in graph.items():
        c, e = checked[k], final[k]
        row = {field: g[field] for field in ("dataset", "qid", "group")}
        if any(r[field] != value for r in (c, e) for field, value in row.items()):
            raise ValueError(f"Dataset or group mismatch for {k}")
        method = "event" if e["kind"] else "checked" if c["direct"] == "1" else "generated"
        row.update(method=method, reason=e["kind"] or c["reason"], path=e["path"],
                   proof_units=e["units"] or c["units"])
        for i, suffix in enumerate(("", "2"), 1):
            if g["full"+suffix] != c["baseline"+suffix] or c["checked"+suffix] != e["prior"+suffix]:
                raise ValueError(f"Baseline mismatch for {k} round {i}")
            for stage in STAGES:
                source = g if stage in ("plain", "evidence") else c if stage in ("linked", "checked") else e
                field = "full" if stage == "evidence" else stage
                grade = source[field + suffix]
                if grade not in ("0", "1"):
                    raise ValueError(f"Invalid grade for {k} at {stage}")
                row[f"{stage}_{i}"] = int(grade)
        yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", action="store_true", help="Print the reconstructed CSV to stdout")
    args = parser.parse_args()
    verify_method()
    rows = list(joined())
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    if args.csv:
        print(buf.getvalue(), end="")
        return
    if (HERE / "baseline.csv").read_text(encoding="utf-8") != buf.getvalue():
        raise ValueError("The reconstructed records do not match baseline.csv")
    for name in ("v3", "fresh", "challenge"):
        group = [r for r in rows if r["dataset"] == name]
        print(f"{name}  n={len(group)}  groups={len({r['group'] for r in group})}  "
              f"methods={dict(Counter(r['method'] for r in group))}")
        for stage in STAGES:
            print(f"  {stage:<10}", *(sum(r[f"{stage}_{i}"] for r in group) for i in (1, 2)))


if __name__ == "__main__":
    main()
