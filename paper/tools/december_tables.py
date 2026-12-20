"""Generate the manuscript tables from per-question ablation scores.

Run from the project root with evaluation/.venv/bin/python. Requires NumPy.
"""
import argparse
import csv
import json
import runpy
from math import comb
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
        return list(csv.DictReader(stream, delimiter="\t" if path.suffix == ".tsv" else ","))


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
    clusters = np.array([q["group"] for q in kin])
    if len(set(clusters)) != 21:
        raise ValueError("Kinship cluster count changed")
    for i, estimate in enumerate(paired_deltas(diff, clusters, seed)):
        changes = diff[:, i]
        net = [changes[clusters == c].sum() for c in set(clusters)]
        gains, losses = sum(d > 0 for d in net), sum(d < 0 for d in net)
        n = gains + losses
        p = min(1, 2 * sum(comb(n, j) for j in range(min(gains, losses) + 1)) / 2**n)
        yield [i + 1, sum(changes > 0), sum(changes < 0), sum(changes == 0),
               estimate, f"{gains}/{losses}", f"{p:g}"]


def prefix_effects(retrieval, seed):
    """Separate changes to the ranked core from the two ordered additions."""
    prefixes = rows(PAPER / "record" / "retrieval_prefixes.csv")
    by_id = {(r["dataset"], r["qid"]): r for r in prefixes}
    expected = {(r["dataset"], r["qid"]) for r in retrieval if r["dataset"] in ("v3", "gt")}
    if len(prefixes) != len(by_id) or by_id.keys() != expected:
        raise ValueError("Prefix and full-list scores must match one to one")
    comparisons = [
        ("D0$-$N", "D0_core", "N_core"),
        ("D1$-$D0", "D1_core", "D0_core"),
        ("D1$-$A1", "D1_core", "A1_core"),
        (r"\midrule Add event", "D1_registry", "D1_core"),
        ("Then add BM25", "D1_x", "D1_registry"),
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


def subgroup_rows(retrieval):
    """Separate question types from the post hoc selection of eligible routes."""
    labels = {
        "v3": {"消歧": "Disambiguation", "時序": "Temporal", "多跳": "Multi-hop", "親屬": "Kinship"},
        "gt": {"VERSE_LOOKUP": "Verse lookup", "TOPIC_QUESTION": "Topics", "PERSON_QUESTION": "People",
               "EVENT_QUESTION": "Events", "GENERAL_BIBLE_QUESTION": "Bible knowledge"},
    }

    def summary(name, subset):
        no_walk, literal, d0, d1 = np.array([
            [float(row[f"{arm}_x"]) for row in subset] for arm in ("N", "L0", "D0", "D1")
        ])
        return [name, len(subset), *(f"{100*x.mean():.2f}" for x in (no_walk, literal, d1)),
                *(f"$ {100*x.mean():+.2f}$" for x in (d0 - no_walk, d1 - d0, d1 - no_walk)),
                f"{sum(d1 > no_walk)}/{sum(d1 < no_walk)}"]

    for ds, names in labels.items():
        group = [r for r in retrieval if r["dataset"] == ds]
        if {r["category"] for r in group} != names.keys():
            raise ValueError(f"Unexpected categories for {ds}")
        for category, label in names.items():
            if category == "VERSE_LOOKUP":
                label = r"\midrule " + label
            yield summary(label, [r for r in group if r["category"] == category])
        if ds == "v3":
            yield summary("Non-kinship", [r for r in group if r["category"] != "親屬"])
            yield summary("All complex", group)
        else:
            yield summary("All general", group)
            yield summary("Walk eligible", [r for r in group if r["route"] not in ("R1", "R2")])


def nonkin_rows(retrieval, seed):
    group = [r for r in retrieval if r["dataset"] == "v3" and r["category"] != "親屬"]
    clusters = [r["cluster"] for r in group]
    kin_clusters = {r["cluster"] for r in retrieval if r["dataset"] == "v3" and r["category"] == "親屬"}
    if (len(group), len(set(clusters)), len(kin_clusters.intersection(clusters))) != (119, 66, 10):
        raise ValueError("Unexpected non-kinship question clusters")
    pairs = [("L0", "N"), ("D1", "N"), ("L0", "D1")]
    diff = np.array([[float(q[a + "_x"]) - float(q[b + "_x"]) for a, b in pairs] for q in group])
    for (a, b), estimate in zip(pairs, paired_deltas(diff, clusters, seed), strict=True):
        coverage = [(int(q[a + "_y"]), int(q[b + "_y"])) for q in group]
        yield [a + "$-$" + b, estimate, sum(x for x, y in coverage), sum(y for x, y in coverage),
               coverage.count((1, 0)), coverage.count((0, 1))]


def route_rows(retrieval):
    routes = ("R1", "R2", "R3", "R4", "R5", "R6", "fallback")
    if len(retrieval) != 767 or any(r["route"] not in routes for r in retrieval):
        raise ValueError("Unexpected size or route in the retrieval archive")
    for route in routes:
        counts, effects = [], []
        for ds in ("gt", "v3", "dev"):
            group = [r for r in retrieval if r["dataset"] == ds and r["route"] == route]
            counts.append(len(group))
            if ds != "dev":
                delta = [float(r["D1_x"]) - float(r["N_x"]) for r in group]
                effects.append(f"$ {100*mean(delta):+.2f}$" if group else "--")
        yield [route, *counts, *effects]


def transitions():
    records = rows(R3 / "answer_pairs.csv")
    for label, direction in (("Higher", 1), ("Equal", 0), ("Lower", -1), (r"\midrule All", None)):
        pairs = [(r["before"], r["after"]) for r in records
                 if direction is None or np.sign(float(r["recall_change"])) == direction]
        same = sum(a == b for a, b in pairs)
        up, down = pairs.count(("0", "1")), pairs.count(("2", "1"))
        if up + down + same != len(pairs):
            raise ValueError("Unreported grade transition in the follow-up")
        yield [label, len(pairs), up, same, down]


def family_rows():
    """Archived arms in presentation order: base, labels, verification, co-mention."""
    arms = ("A", "D", "B", "C")
    records = rows(R3 / "generalization" / "pairs.tsv")
    if len(records) != 68 or len({r["qid"] for r in records}) != 68:
        raise ValueError("Unexpected family question set")
    cousins = [r for r in records if r["qid"].startswith("C")]
    groups = {
        "Cousins, original": [r for r in cousins if r["qid"].endswith("a")],
        "Cousins, reversed": [r for r in cousins if r["qid"].endswith("b")],
        "Siblings and lists": [r for r in records if r["qid"].startswith("S")],
    }
    if [len(group) for group in groups.values()] != [4, 4, 60]:
        raise ValueError("Unexpected family question types")
    for label, subset in [*groups.items(), (r"\midrule All", records)]:
        yield [label, len(subset), *(sum(int(r[f"{arm}_ok"]) for r in subset) for arm in arms)]


def aligned_grades(records, arms, n):
    """Require exactly one valid score for each (method, question) pair."""
    grades = {arm: {} for arm in arms}
    for row in records:
        arm, key = row["arm"], row["qid"]
        grade = row.get("grade") or row["right"] + row["cite"]
        if key in grades[arm] or grade not in {"0S", "1S", "0N", "1N", "0E", "1E"}:
            raise ValueError(f"Invalid or duplicate grade for {arm}/{key}")
        grades[arm][key] = grade
    first = grades[arms[0]]
    if len(first) != n or any(group.keys() != first.keys() for group in grades.values()):
        raise ValueError(f"Expected matched scores on {n} questions")
    return [list(group.values()) for group in grades.values()]


def complete_answers(retrieval):
    path = RUNS / "2026-12-19_revision" / "scores.csv"
    arms = ("N", "L0", "D1")
    records = [r for r in rows(path) if r["run"] == "v3"]
    scores = aligned_grades(records, arms, 154)
    totals = [[arm, sum(g[0] == "1" for g in group), group.count("1S"),
               *(sum(g[1] == c for g in group) for c in "SEN")]
              for arm, group in zip(arms, scores, strict=True)]
    questions = {r["qid"]: r for r in retrieval if r["dataset"] == "v3"}
    for row in records:
        if row["all_hit"] != questions[row["qid"]][row["arm"] + "_y"]:
            raise ValueError(f"Inconsistent retrieval coverage for {row['qid']}")
    by_type = []
    for category, label in (("消歧", "Disambiguation"), ("時序", "Temporal"),
                            ("多跳", "Multi-hop"), ("親屬", "Kinship"), (None, r"\midrule All")):
        subset = [r for r in records if category is None or questions[r["qid"]]["category"] == category]
        d1 = [r for r in subset if r["arm"] == "D1"]
        hits = [r for r in d1 if r["all_hit"] == "1"]
        by_type.append([label, len(d1),
                        *(sum(int(r["right"]) for r in subset if r["arm"] == arm) for arm in arms),
                        sum(r["right"] + r["cite"] == "1S" for r in d1),
                        f"{sum(r['right'] == '0' for r in hits)}/{len(hits)}"])
    return totals, by_type


def service_panels():
    # Use each round's first panel before tuning on its answers. IX is post hoc.
    panels = [
        ("grounding", "H", 35, "Lookup and prompting"),
        ("witness", "W", 42, "Verse witnesses"),
        ("semantic", "S", 42, "Kinship semantics"),
        ("kin_paths", "N", 42, "Multi-hop paths"),
        ("kin_extract", "Q", 36, "Relation extraction"),
        ("kin_bridge", "B", 36, "Missing links"),
        ("answer_verify", "A", 36, "Answer verification"),
        ("answer_parts", "C", 36, "Subquestions"),
        ("answer_roles", "K", 36, "Person roles"),
        ("semantic_plan", "M", 36, "Question planning"),
        ("bidirectional", "I", 36, "Inverse relations"),
    ]
    for folder, panel, n, label in panels:
        date = "2026-12-20" if panel in ("M", "I") else "2026-12-19"
        raw = rows(RUNS / f"{date}_{folder}" / "results.csv")
        subset = (r for r in raw if r.get("run", "backend") == "backend"
                  and r["qid"][:-2] == panel and r["qid"][-2:].isdigit())
        arms = ("base", "candidate") if panel == "H" else ("old", "new")
        scores = aligned_grades(subset, arms, n)
        yield [panel, label, n, *(sum(g[0] == "1" for g in group) for group in scores),
               *(group.count("1S") for group in scores)]


def review_rows():
    # Replay and service panels have different prompts and cannot be pooled.
    folder = RUNS / "2026-12-20_selective_review"
    report = runpy.run_path(str(folder / "scores.py"))["check"]()
    if report != json.loads((folder / "summary.json").read_text()):
        raise ValueError("Selective review summary differs from paired grades")
    for group, label in (("D1", "D1"), ("P", "Earlier"), ("Q", "Fresh")):
        data = report[group]
        yield [label, data["n"], *(data[arm][metric] for metric in ("correct", "supported", "calls")
                                    for arm in ("before", "after"))]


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
        means.append([arm, labels[arm[0]], {"": "--", "0": "Off", "1": "On"}[arm[1:]],
                      f"{100*step:.2f}", round(complete*v3["n"]),
                      f"{100*verse:.2f}", f"{100*anchor:.2f}"])
    data.append(macro("retrievalRows", means))
    # The first three comparisons were specified as primary in the design.
    contrasts = [("Joint", "D1-N"), ("Replacement", "D1-D0"),
                 ("Second round", "D1-A1"), ("Walk alone", "D0-N"),
                 ("Literal", "L0-N"), ("Dense seeds", "B1-L1"),
                 ("Parallel", "A1-B1")]
    data.append(macro("differenceRows", [
        [label, pair.replace("-", "$-$"), interval(v3, pair, 0), interval(gt, pair, 0)] for label, pair in contrasts
    ]))

    data.append(macro("prefixRows", prefix_effects(retrieval, stats["SEED"])))
    data.append(macro("subgroupRows", subgroup_rows(retrieval)))
    data.append(macro("nonkinRows", nonkin_rows(retrieval, stats["SEED"])))
    data.append(macro("routeRows", route_rows(retrieval)))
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
            if q["method"] == "event" and q[f"plain_{i}"] != q[f"checked_{i}"]:
                raise ValueError(f"Sources and Verified grades differ on {q['qid']}")
            checked = q[f"checked_{i}"]
            if q["method"] != "checked" and q[f"linked_{i}"] != checked:
                raise ValueError(f"Changed fallback score for {q['qid']}")
            if q["method"] != "event" and any(q[f"{s}_{i}"] != checked
                    for s in ("quotes", "steps", "full", "event")):
                raise ValueError(f"Episode comparison changed an ineligible item {q['qid']}")
    stages = [("Sources", "plain"), ("Card", "linked"), ("Verified", "checked"), ("Hybrid", "event")]
    answers = []
    previous = None
    for label, stage in stages:
        counts = [sum(int(q[f"{stage}_{i}"]) for q in kin) for i in (1, 2)]
        change = "--" if previous is None else ", ".join(f"{v-u:+d}" for v, u in zip(counts, previous))
        answers.append([label, scores(kin, stage), change, scores(direct, stage),
                        *(scores(g, stage) for g in groups[1:])])
        previous = counts
    data.append(macro("answerRows", answers))
    data.append(macro("cardEffectRows", card_effects(kin, stats["SEED"])))
    paths = json.loads((KIN / "role_paths.json").read_text(encoding="utf-8"))
    if paths.keys() != {r["qid"] for r in affected}:
        raise ValueError("Event paths do not cover the event subset")
    cases = []
    variants = ("plain", "quotes", "steps", "full", "event")
    for r in sorted(affected, key=lambda row: row["qid"]):
        item = paths[r["qid"]]
        key = r["qid"].split("_")[-1]
        counts = f"{len(item['outside'])}/{len(item['units'])}"
        cases.append([key, *GLOSSES[key], counts, *(scores([r], stage) for stage in variants)])
    cases.append([r"\midrule Total", "", "", f"{sum(len(p['outside']) for p in paths.values())}/"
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
    for value, label in (("1", "All steps"), ("0", "Some missing"), (None, r"\midrule All kinship")):
        subset = [q for q in kin if value is None or items[q["qid"]]["D1_y"] == value]
        strata.append([label, len(subset), *(scores(subset, stage)
                        for _, stage in stages)])
    data.append(macro("stratumRows", strata))
    data.append(macro("multiPersonRows", multi_person_rows(retrieval)))
    data.append(macro("transitionRows", transitions()))
    data.append(macro("familyRows", family_rows()))
    totals, by_type = complete_answers(retrieval)
    data.append(macro("completeAnswerRows", totals))
    data.append(macro("answerTypeRows", by_type))
    data.append(macro("servicePanelRows", service_panels()))
    data.append(macro("reviewRows", review_rows()))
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
