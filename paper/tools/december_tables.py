"""Generate the manuscript tables from per-question ablation scores.

Run from the project root with evaluation/.venv/bin/python. Requires NumPy.
"""
import argparse
import csv
import json
import runpy
from pathlib import Path
from statistics import mean

import numpy as np

PAPER = Path(__file__).resolve().parents[1]
RUNS = PAPER.parent / "evaluation" / "experiments"
WALK = RUNS / "2026-12-17_kg_ablation"
KIN = RUNS / "2026-12-17_kin_events"
R3 = RUNS / "2026-12-18_r3"
TARGET = PAPER / "latex" / "measurements.tex"

# English glosses of the episode paths in role_paths.json.
GLOSSES = {
    "A11": ("Woman in the garden", "Eve is Irad's great-grandmother."),
    "A12": ("Child who died", "The child is Solomon's older full brother."),
    "A13": ("Young Levite hired by Micah", "Aaron is his grandfather's elder brother."),
    "B01": ("Woman formed from a rib", "Eve is Enosh's paternal grandmother."),
    "B04": ("Mother of Zebedee's sons", "The unnamed woman is John's mother."),
    "B16": ("Woman at the window", "Ethbaal is Joram's maternal grandfather."),
    "B22": ("Daughter who greeted Jephthah", "She is a niece of her father's half-brothers."),
}


def rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def macro(name, records):
    lines = [" & ".join(map(str, record)) + r" \\" for record in records]
    return r"\newcommand{\%s}{%%" % name + "\n" + "\n".join(lines) + "%\n}\n"


def interval(group, comparison, metric):
    result = group["pairs"][comparison]
    delta = result["delta_pp"][metric]
    low, high = result["ci95_pp"][metric]
    return rf"$ {delta:+.2f}\;[{low:.2f},{high:.2f}]$"


def scores(group, stage):
    return ", ".join(str(sum(int(r[f"{stage}_{i}"]) for r in group)) for i in (1, 2))


def paired_deltas(diff, clusters, seed):
    """Bootstrap question-weighted differences with one draw for all columns."""
    _, ix, sizes = np.unique(clusters, return_inverse=True, return_counts=True)
    n = len(sizes)
    sums = np.zeros((n, diff.shape[1]))
    np.add.at(sums, ix, diff)
    draws = np.random.default_rng(seed).multinomial(n, np.full(n, 1 / n), size=10000)
    estimates = 100 * (draws @ sums) / (draws @ sizes)[:, None]
    bounds = np.percentile(estimates, [2.5, 97.5], axis=0)
    for mean, (low, high) in zip(100 * diff.mean(axis=0), bounds.T, strict=True):
        yield rf"$ {mean:+.2f}\;[{low:.2f},{high:.2f}]$"


def card_effects(kin, seed):
    """Post hoc paired intervals by run, resampling whole question clusters."""
    diff = np.array([[int(q[f"checked_{i}"]) - int(q[f"linked_{i}"])
                      for i in (1, 2)] for q in kin])
    clusters = [q["group"] for q in kin]
    if len(set(clusters)) != 21:
        raise ValueError("Kinship cluster count changed")
    for i, estimate in enumerate(paired_deltas(diff, clusters, seed)):
        changes = diff[:, i]
        yield [i + 1, sum(changes > 0), sum(changes < 0), sum(changes == 0), estimate]


def prefix_effects(retrieval, seed):
    """Separate changes to the ranked core from the two ordered additions."""
    prefixes = rows(PAPER / "record" / "retrieval_prefixes.csv")
    by_id = {(r["dataset"], r["qid"]): r for r in prefixes}
    expected = {(r["dataset"], r["qid"]) for r in retrieval if r["dataset"] in ("v3", "gt")}
    if len(prefixes) != len(by_id) or by_id.keys() != expected:
        raise ValueError("Prefix and full-list scores must match one to one")
    comparisons = [
        ("Walk alone", "D0_core", "N_core"),
        ("Replacement", "D1_core", "D0_core"),
        ("Second round", "D1_core", "A1_core"),
        ("Event addition", "D1_registry", "D1_core"),
        ("BM25 addition", "D1_x", "D1_registry"),
    ]
    columns = [[name for name, _, _ in comparisons]]
    for dataset in ("v3", "gt"):
        group = [r | by_id[dataset, r["qid"]] for r in retrieval if r["dataset"] == dataset]
        diff = np.array([[float(q[a]) - float(q[b]) for _, a, b in comparisons] for q in group])
        columns.append(paired_deltas(diff, [r["cluster"] for r in group], seed))
    return zip(*columns, strict=True)


def multi_person_rows(original):
    revised = rows(R3 / "retrieval_scores.csv")
    routes = {(r["dataset"], r["qid"]): r["route"] for r in original}
    ids = {(r["dataset"], r["qid"]) for r in revised}
    if len(routes) != len(original) or len(ids) != len(revised) or ids != routes.keys():
        raise ValueError("Unexpected question set in the R3 follow-up")
    changed = set()
    for row in revised:
        key = row["dataset"], row["qid"]
        old, new = routes[key], row["route"]
        if old != new and (old not in ("R4", "R6") or new != "R3"):
            raise ValueError(f"Unexpected route change for {key}")
        if row["changed"] == "1":
            changed.add(key)
    graded = rows(R3 / "answer_pairs.csv")
    if len(graded) != len(changed) or changed != {(r["dataset"], r["qid"]) for r in graded}:
        raise ValueError("Graded pairs must cover exactly the changed input lists")
    for code, name in (("gt", "General"), ("v3", "Complex"), ("dev", "Earlier development")):
        subset = [r for r in revised if r["dataset"] == code]
        recall = [100 * mean(float(r[col]) for r in subset) for col in ("recall_before", "recall_after")]
        yield [name, len(subset), sum(r["route"] == "R3" for r in subset),
               sum(int(r["changed"]) for r in subset), *(f"{v:.2f}" for v in recall)]


def render():
    retrieval = rows(WALK / "scores.csv")
    stats = runpy.run_path(str(WALK / "summarize.py"))
    report = {}
    for dataset, size in (("v3", 154), ("gt", 500)):
        group = [r for r in retrieval if r["dataset"] == dataset]
        if len(group) != size or len({r["qid"] for r in group}) != size:
            raise ValueError(f"Unexpected or duplicate questions in {dataset}")
        report[dataset] = stats["summarize"](dataset, group)
    v3, gt = report["v3"], report["gt"]
    data = ["% Generated from paired question scores by paper/tools/december_tables.py.\n"]
    labels = {"N": "No walk", "L": "Literal", "B": "Seeded",
              "A": "Parallel", "D": "Two rounds"}
    means = []
    for arm in stats["ARMS"]:
        step, complete = v3["means"][arm]
        verse, anchor = gt["means"][arm]
        means.append([labels[arm[0]], {"": "--", "0": "Off", "1": "On"}[arm[1:]],
                      f"{100*step:.2f}", round(complete*v3["n"]),
                      f"{100*verse:.2f}", f"{100*anchor:.2f}"])
    data.append(macro("retrievalRows", means))
    # The first three comparisons were specified as primary in the design.
    contrasts = [("Walk + replacement", "D1-N"), ("Replacement", "D1-D0"),
                 ("Second round", "D1-A1"), ("Walk alone", "D0-N"),
                 ("Literal names", "L0-N"), ("Dense seeds", "B1-L1"),
                 ("Parallel links", "A1-B1")]
    data.append(macro("differenceRows", [
        [label, interval(v3, pair, 0), interval(gt, pair, 0)] for label, pair in contrasts
    ]))

    data.append(macro("prefixRows", prefix_effects(retrieval, stats["SEED"])))
    baseline = rows(KIN / "baseline.csv")
    groups = [[r for r in baseline if r["dataset"] == name]
              for name in ("v3", "fresh", "challenge")]
    kin = groups[0]
    affected = [r for r in kin if r["method"] == "event"]
    direct = [r for r in kin if r["method"] == "checked"]
    if ([len(g) for g in groups + [affected, direct]] != [35, 8, 12, 7, 17]
            or len(baseline) != 55 or len({r["qid"] for r in baseline}) != 55):
        raise ValueError("Manuscript group sizes have changed")
    for q in baseline:
        for i in (1, 2):
            checked = q[f"checked_{i}"]
            if q["method"] != "checked" and q[f"linked_{i}"] != checked:
                raise ValueError(f"Changed fallback score for {q['qid']}")
            if q["method"] != "event" and any(q[f"{s}_{i}"] != checked
                    for s in ("quotes", "steps", "full", "event")):
                raise ValueError(f"Episode comparison changed an ineligible item {q['qid']}")
    data.append(macro("answerRows", [
        [label, *(scores(g, stage) for g in groups + [direct])]
        for label, stage in (("Sources", "plain"), ("Card", "linked"),
                             ("Verified", "checked"), ("Hybrid", "event"))
    ]))
    data.append(macro("cardEffectRows", card_effects(kin, stats["SEED"])))
    paths = json.loads((KIN / "role_paths.json").read_text(encoding="utf-8"))
    if paths.keys() != {r["qid"] for r in affected}:
        raise ValueError("Event paths do not cover the event subset")
    cases = []
    variants = ("quotes", "steps", "full", "event")
    for r in sorted(affected, key=lambda row: row["qid"]):
        item = paths[r["qid"]]
        key = r["qid"].split("_")[-1]
        counts = f"{len(item['outside'])}/{len(item['units'])}"
        cases.append([*GLOSSES[key], counts, *(scores([r], stage) for stage in variants)])
    cases.append([r"\midrule Total", "", f"{sum(len(p['outside']) for p in paths.values())}/"
                  f"{sum(len(p['units']) for p in paths.values())}",
                  *(scores(affected, stage) for stage in variants)])
    data.append(macro("caseRows", cases))

    # Post hoc stratification. Each original D1 step indicator precedes any card.
    items = {r["qid"]: r for r in retrieval
             if r["dataset"] == "v3" and r["qid"].startswith("V3_KIN_")}
    if len(items) != len(kin) or items.keys() != {r["qid"] for r in kin}:
        raise ValueError("Retrieval and answer IDs must match one to one")
    for q in kin:
        hit = items[q["qid"]]
        if hit["cluster"] != q["group"] or hit["D1_y"] not in ("0", "1"):
            raise ValueError(f"Inconsistent cluster or step indicator for {q['qid']}")
    strata = []
    for value, label in (("1", "All steps"), ("0", "Some missing")):
        subset = [q for q in kin if items[q["qid"]]["D1_y"] == value]
        strata.append([label, len(subset), *(scores(subset, stage)
                        for stage in ("plain", "checked", "event"))])
    data.append(macro("stratumRows", strata))
    data.append(macro("multiPersonRows", multi_person_rows(retrieval)))
    return "\n".join(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Fail if the TeX tables differ")
    args = parser.parse_args()
    content = render()
    if args.check:
        if TARGET.read_text(encoding="utf-8") != content:
            raise SystemExit("Regenerate measurements.tex with december_tables.py")
        print("Manuscript tables match the paired scores.")
    else:
        TARGET.write_text(content, encoding="utf-8")
