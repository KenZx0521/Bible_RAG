"""Score pairs.py output with the frozen GT, V3 and development-set rulers."""

import argparse
import csv
import json
import sys
from pathlib import Path
from statistics import mean, median

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "2026-12-06_complex_v3"))
sys.path.insert(0, str(HERE.parent / "2026-11-03_kg_walk_eval"))
import v3_eval as v
import complex_eval as dev
from src.gt_v2 import load_ground_truth_v2
from src.slot_coverage import build_ruler

OUT = Path("evaluation/results_r3_pairs_20261218")
META = json.loads((HERE.parent / "2026-12-17_kg_ablation/run.json").read_text())
BUILD = META["build"]


def ruler_for(group):
    if group == "gt":
        gt = load_ground_truth_v2()
        assert gt.sha256 == META["gt_v2"]
        by_id = {q.question_id: q for q in gt.items}
        ruler = build_ruler(gt.slot_universe, BUILD, v.CONTRACTS / BUILD)
        return by_id, lambda q, src: ruler.verse_metrics(q, v.parse_sources(src))
    module = v if group == "v3" else dev
    grid = v.load_verse_index(v.CONTRACTS / BUILD, BUILD)

    def score(q, src):
        hits = module._hops_hit(q, {"sources": src}, grid)
        return mean(hits), int(all(hits))

    return {q["qid"]: q for q in module.load_questions()}, score


def score_group(group, out):
    by_id, score = ruler_for(group)
    rows = list(map(json.loads, (out / f"{group}.jsonl").read_text().splitlines()))
    assert len(rows) == len(by_id) and {r["qid"] for r in rows} == by_id.keys()
    data, times = [], []
    for row in rows:
        key = row["qid"]
        before, after = row["before"], row["after"]
        x, y = score(by_id[key], before)
        a, b = score(by_id[key], after)
        changed = [s["id"] for s in before] != [s["id"] for s in after]
        pair = row["pair"]
        if pair:
            times.append(pair["ms"])
        data.append(dict(dataset=group, qid=key, route=row["route"], queried=int(bool(pair)),
                         candidates=len(pair["matches"]) if pair else 0, changed=int(changed),
                         selected=sum(s["strategy"] == "person_pair" for s in after),
                         recall_before=x, recall_after=a, coverage_before=y, coverage_after=b))
    print(group, "median graph read ms", median(times))
    for subset in (data, [r for r in data if r["route"] == "R3"]):
        print(len(subset), "questions", {k: sum(bool(r[k]) for r in subset)
                                         for k in ("queried", "candidates", "changed", "selected")})
        for metric in ("recall", "coverage"):
            pairs = [(r[metric + "_before"], r[metric + "_after"]) for r in subset]
            print(metric, *(round(100 * mean(arm), 4) for arm in zip(*pairs)),
                  "wins", sum(a > b for b, a in pairs), "losses", sum(a < b for b, a in pairs))
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uncapped", action="store_true", help="score the initial unrestricted ranking")
    out = OUT if parser.parse_args().uncapped else OUT / "single"
    data = [r for group in ("gt", "v3", "dev") for r in score_group(group, out)]
    with (out / "scores.csv").open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(data[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)
