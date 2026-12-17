"""Recheck V3 against the recorded source IDs and verdicts, without rejudging."""
import json
import sys
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path
from statistics import mean

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "2026-12-06_complex_v3"))
import v3_eval as v  # noqa: E402

BUILD = "b20261103_615c1ceb"
ROOT = v.QUESTIONS.parents[1]
RUN = ROOT / "run_r15c6"
grid = v.load_verse_index(v.CONTRACTS / BUILD, BUILD)
assert json.loads((RUN / "health.json").read_text())["build_id"] == BUILD
questions = v.load_questions()
rows = {arm: v._as_worded(questions, v._done(RUN / f"{arm}.jsonl")) for arm in v.ARMS}
scores = {}
for arm, records in rows.items():
    judged = json.loads((RUN / f"{arm}.scores.json").read_text())
    v._same_or_stop(arm, questions, records, judged)
    scores[arm] = {k: v._coverage(item) for k, item in judged.items()}

items = {q["qid"]: q for q in questions}
assert len(items) == 154
assert all(v._ids(rows[g][k]) == v._ids(rows[a][k]) for k in items
           for g, a in (("G", "G2"), ("R", "R2"), ("G", "R"), ("N", "N2")))
hits = {a: {k: v._hops_hit(q, rows[a][k], grid) for k, q in items.items()} for a in ("G", "N")}
full = {a: {k: Fraction(all(h)) for k, h in by_q.items()} for a, by_q in hits.items()}
recall = {a: {k: Fraction(sum(h), len(h)) for k, h in by_q.items()} for a, by_q in hits.items()}
coverage = {a: {k: (scores[a][k] + scores[a + "2"][k]) / 2 for k in items} for a in ("G", "N")}
for name, value in (("coverage", coverage), ("hop recall", recall), ("all hops", full)):
    print(name, {a: float(mean(vals.values())) for a, vals in value.items()},
          v._paired(questions, value["G"], value["N"], by="cluster"))
for arm in ("N", "G", "G2", "S"):
    lengths = [sum(len(s["context"]) for s in r["sources"]) + len((r["aux_card"] or {}).get("text", ""))
               for r in rows[arm].values()]
    print(arm, "mean sources, mean context + card characters",
          mean(len(r["sources"]) for r in rows[arm].values()), mean(lengths))
print("by category")
for category in sorted({q["category"] for q in questions}):
    group = [k for k in items if items[k]["category"] == category]
    print(category, len(group), "N/G all", *(sum(full[a][k] for k in group) for a in ("N", "G")),
          "coverage delta", float(mean(coverage["G"][k]-coverage["N"][k] for k in group)))
print("route", Counter(r["route"] for r in rows["G"].values()))
evidence = {k for k, r in rows["G"].items() if "kin_evidence" in r["strategies"]}
checks = Path(__file__).with_name("staging_ids.jsonl")
probes = {r["qid"]: r for r in map(json.loads, checks.read_text().splitlines())}
assert evidence == probes.keys()
for k, test in probes.items():
    assert test["G"] == v._ids(rows["G"][k]) == test["W"]
    assert test["N"] == v._ids(rows["N"][k])
print("Staging W and G match for all kin_evidence items", sorted(evidence))
print("all hops transition (N,G)", Counter((int(full["N"][k]), int(full["G"][k])) for k in items))
change = Counter()
for k in items:
    g, n = v._ids(rows["G"][k]), v._ids(rows["N"][k])
    change[g != n, any(s["strategy"] == "graph_walk" for s in rows["G"][k]["sources"])] += 1
print("Ordered sources changed, walk-only source present", change)
for k in ("V3_MH_A12", "V3_MH_A09"):
    print(k, "N/G", v._ids(rows["N"][k]), v._ids(rows["G"][k]), "coverage delta",
          float(coverage["G"][k] - coverage["N"][k]))
print("Hop recall G vs N", Counter((recall["G"][k] > recall["N"][k]) -
                                    (recall["G"][k] < recall["N"][k]) for k in items))

store = v.CONTRACTS.parent
terms = json.loads((v.CONTRACTS / BUILD / "routing_lexicon.json").read_text())
for partition in ("names", "aliases", "divine"):
    entries = [x for x in terms[partition] if x["routable"]]
    targets = [t for x in entries for t in x["targets"]]
    print(partition, len(entries), Counter(tuple(t["route_types"]) for t in targets),
          "person refs", sorted({t["ref"] for t in targets if "Person" in t["route_types"]}))

layer = json.loads((store / "releases" / f"{BUILD}.json").read_text())["layers"]["graph"]
directory = store / "layers/graph" / layer
nodes = {x["id"]: x for x in map(json.loads, (directory / "kg_nodes.jsonl").read_text().splitlines())}
names, linked, parallel, members = (defaultdict(set) for _ in range(4))
person_count = Counter()
for e in map(json.loads, (directory / "kg_edges.jsonl").read_text().splitlines()):
    a, b = e["src"], e["dst"]
    if e["type"] == "MENTIONS" and e["src_kind"] == "Passage":
        names[a].add(b)
        linked[b].add(a)
    if e["type"] == "PARALLEL":
        parallel[a].add(b)
        parallel[b].add(a)
    if e["type"] == "HAS_PASSAGE" and e["src_kind"] == "Pericope":
        members[a].add(b)
    if e["type"] == "NAMED":
        person_count[b] += 1
print("Names linked to 0/1/multiple people", Counter(min(2, person_count[n]) for n in nodes if nodes[n]["kind"] == "Name"))


def rank(values, k):
    return sorted(values, key=lambda p: (-values[p], p))[:k]


def spread(seeds, literal, include_parallel):
    """Mirror WALK_ROUND with the archived r15 limits and weights."""
    activated = Counter(literal)
    for pid, weight in seeds.items():
        for n in names[pid]:
            activated[n] += weight
    activation = {n: round(w * nodes[n]["props"]["idf"], 9) for n, w in activated.items()
                  if nodes[n]["props"]["df"] <= 150}
    scores = Counter()
    for n in rank(activation, 30):
        for pid in linked[n]:
            scores[pid] += activation[n] * nodes[n]["props"]["idf"]
    scores = Counter({p: round(s, 9) for p, s in scores.items()})
    if include_parallel:
        bonus = Counter()
        for pid, weight in seeds.items():
            for section in parallel[nodes[pid]["props"]["pericope_id"]]:
                for p in members[section]:
                    bonus[p] += .5 * weight
        scores.update({p: round(w, 9) for p, w in bonus.items()})
    return scores, set(rank(activation, 30))


def walk_lists(walk):
    literal = [s for s in walk["seeds"] if s.startswith("nm:")]
    seeds = {s: 1 / i for i, s in enumerate(walk["seeds"], 1) if s.startswith("ps:")}
    first, retained = spread(seeds, literal, True)
    scale = max(first.values(), default=1)
    second = spread({p: first[p] / scale for p in rank(first, 20)}, [], False)[0]
    final = {p: round(first[p] + 0.5 * second[p], 9) for p in first.keys() | second.keys()}
    assert rank(final, 10) == [p for p, _ in walk["passages"]]
    return seeds, set(literal), retained, first, rank(first, 10), rank(final, 10)


def potential_hits(k, passages):
    """Unbudgeted union of N with full passages. Measures candidate availability only."""
    extra = [{"id": p, "book": "", "start_key": nodes[p]["props"]["start_key"],
              "end_key": nodes[p]["props"]["end_key"]} for p in passages]
    return v._hops_hit(items[k], {"sources": rows["N"][k]["sources"] + extra}, grid)


paths = Counter()
totals = Counter()
diagnostics = Counter()
for k, row in rows["G"].items():
    walk = row["walk"]
    seeds, literal, retained, first, top, both = walk_lists(walk)
    diagnostics["changed set"] += set(top) != set(both)
    for s in row["sources"]:
        if s["strategy"] != "graph_walk":
            continue
        pid = s["id"]
        diagnostics["added"] += 1
        diagnostics["in first round top10"] += pid in top
        diagnostics["reachable in first round"] += pid in first
        if names[pid] & literal & retained:
            shortest = 1
        elif any(names[pid] & names[seed] & retained for seed in seeds):
            shortest = 2
        else:
            assert pid in first  # first-round PARALLEL path
            shortest = 3
        paths[shortest, walk["reach"][pid]] += 1
    direct = rank(spread({}, list(literal), False)[0], 10)
    for label, candidates in (("literal names", direct), ("one round", top), ("two rounds", both)):
        hit = potential_hits(k, candidates)
        totals[label, "all"] += all(hit)
        totals[label, "additional steps"] += sum(hit) - sum(hits["N"][k])
print("Two-round replay", diagnostics)
print("Shortest available first-round path vs recorded reach", paths)
print("Potential coverage", totals)
