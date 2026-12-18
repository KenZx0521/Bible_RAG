"""Score the saved ranked cores and registry additions before BM25.

Run with evaluation/.venv/bin/python from the project root. Requires the local
retrieval records and annotation files. Set ABLATION_DIR to replay a second
collection. The CSV contains scores and identifiers only.
"""
import argparse
import csv
import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WALK = ROOT / "evaluation/experiments/2026-12-17_kg_ablation"
TARGET = ROOT / "paper/record/retrieval_prefixes.csv"
sys.path[:0] = [str(WALK), *(str(ROOT / d) for d in ("packages", "backend", "evaluation"))]
import metrics  # Shared question loader, verse alignment, routing bypass and scoring.


def prefix(row, keep_registry):
    """Truncate each arm using its own core length, including shorter lists."""
    arms = {}
    for name, arm in row["arms"].items():
        k = arm["k"]
        extra = arm["strategy"][k:]
        if extra not in (["keyword"], ["event_registry", "keyword"]):
            raise ValueError(f"Unexpected additions for {row['qid']} {name}: {extra}")
        stop = k + int(keep_registry and extra[0] == "event_registry")
        arms[name] = dict(arm, ids=arm["ids"][:stop])
    return dict(row, arms=arms)


def measure(group, archive):
    rows = metrics.read(group)
    observed = metrics.measure(group, rows)
    core = metrics.measure(group, [prefix(r, False) for r in rows])
    registry = metrics.measure(group, [prefix(r, True) for r in rows])
    for row, full, base, added in zip(rows, observed, core, registry, strict=True):
        qid = row["qid"]
        old = archive[group, qid]
        if any(r["qid"] != qid or r["cluster"] != old["cluster"] for r in (full, base, added)):
            raise ValueError(f"Misaligned scores for {qid}")
        off, on = (row["arms"][a] for a in ("D0", "D1"))
        k = off["k"]
        fixed = k if k < 5 else 4
        if k != on["k"] or off["ids"][:fixed] != on["ids"][:fixed]:
            raise ValueError(f"Replacement changed more than the fifth result for {qid}")
        result = dict(dataset=group, qid=qid)
        for arm in ("N", "D0", "D1", "A1"):
            if full[arm][:2] != [float(old[f"{arm}_x"]), float(old[f"{arm}_y"])]:
                raise ValueError(f"Full score differs from the archive for {qid} {arm}")
            if not 0 <= base[arm][0] <= added[arm][0] <= full[arm][0] <= 1:
                raise ValueError(f"Recall decreased when appending a result for {qid} {arm}")
            result[f"{arm}_core"] = base[arm][0]
        result["D1_registry"] = added["D1"][0]
        result["has_registry"] = int(added["D1"][2] > base["D1"][2])
        yield result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if metrics.META != json.loads((WALK / "run.json").read_text()):
        raise ValueError("Retrieval configuration differs from the paired study")
    with (WALK / "scores.csv").open(encoding="utf-8") as stream:
        archive = {(r["dataset"], r["qid"]): r for r in csv.DictReader(stream)}
    records = [r for group in ("v3", "gt") for r in measure(group, archive)]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=records[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    if args.check:
        if buf.getvalue() != TARGET.read_text(encoding="utf-8"):
            raise SystemExit("Saved prefix scores differ from the local retrieval records")
        print(f"Checked {len(records)} paired retrieval records.")
    else:
        TARGET.write_text(buf.getvalue(), encoding="utf-8")


if __name__ == "__main__":
    main()
