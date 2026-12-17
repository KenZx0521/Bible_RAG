"""Exploratory positive control. People and the relevant edges come from the reference-assisted audit."""
import asyncio
import csv
import hashlib
import json
from collections import Counter

from generate import OPTIONS, OUT, STORE, build_context, build_messages, run_jobs
from kin_check import read_graph
from utils.kg import kin_card, kin_terms

# Indices in kin.tsv example_ids, starting at 1. Extra paths provide a relation row only.
# For A05 and A09 insert the common parent actually present in the graph.
PATHS = {
    "A01": ("2145 3145", ""), "A02": ("321", ""), "A03": ("1345", "12"),
    "A05": ("321", ""), "A06": ("213", "43"), "A09": ("2134", ""),
    "A13": ("4321", ""), "A17": ("1234", ""), "A18": ("2134", ""),
    "A19": ("4321", ""), "A22": ("321", ""), "A24": ("4321", ""),
    "B08": ("321", ""), "B19": ("5432", "12"),
}
DEST = OUT / "pilot"


def cards():
    people, _ = read_graph()
    rows, parents = {}, {}
    with (STORE / "layers/graph/graph@46c0eefacbf2/kg_edges.jsonl").open() as f:
        for e in map(json.loads, f):
            if e["type"] not in ("PARENT_OF", "SIBLING_OF", "SPOUSE_OF"):
                continue
            a, b = e["src"], e["dst"]
            assert (a, b) not in rows
            rows[a, b] = rows[b, a] = kin_card._Edge(a, e["type"], b, e["props"]["role"],
                                                       e["props"]["evidence_units"][0])
            if e["type"] == "PARENT_OF":
                parents.setdefault(b, set()).add(a)
    with (OUT / "kin.tsv").open() as f:
        ok = {r["qid"]: r for r in csv.DictReader(f, delimiter="\t") if r["status"] == "match"}
    assert set(ok) == {"V3_KIN_" + s for s in PATHS}
    result = {}
    for qid, r in ok.items():
        ids = r["example_ids"].split()
        paths, extra = PATHS[qid[-3:]]
        labels = {p: people[p]["label"] for p in ids}
        counts = Counter(labels.values())
        lines, conclusions, units = [], [], []
        for pat in (paths + " " + extra).split():
            path = [ids[int(i) - 1] for i in pat]
            walk = []
            for a, b in zip(path, path[1:]):
                if (a, b) in rows:
                    walk.append(rows[a, b])
                else:
                    common = parents[a] & parents[b]
                    parent = min(common, key=lambda p: (people[p]["kin_conflict"], p))
                    assert parent + "(" in r["evidence"]
                    labels[parent] = people[parent]["label"]
                    walk.extend([rows[parent, a], rows[parent, b]])
            for edge in walk:
                for pid in (edge.src, edge.dst):
                    if counts[labels[pid]] > 1:
                        labels[pid] += "（" + kin_card.verse_ref(edge.unit) + "）"
                line = f"{kin_card._relation(edge, labels)}（{kin_card.verse_ref(edge.unit)}）"
                if line not in lines:
                    lines.append(line)
                if edge.unit not in units:
                    units.append(edge.unit)
            if pat in paths.split():
                steps = kin_terms.steps_of(path[0], [(e.src, e.kind, e.dst, e.role) for e in walk])
                conclusion = kin_terms.conclusion(labels[path[0]], labels[path[-1]], steps)
                if conclusion:
                    conclusions.append(conclusion)
        result[qid] = {"rows": [kin_card.HEADER, *lines], "conclusions": conclusions, "units": units}
    return result


async def main():
    DEST.mkdir(exist_ok=True)
    qs = STORE / "reports/complex_v3_20261206/final/questions_v3.json"
    questions = {q["id"]: q["question"] for q in json.loads(qs.read_text())["questions"]}
    raw = {r["qid"]: r for r in map(json.loads, (OUT / "v3.jsonl").read_text().splitlines())}
    jobs, mapping = {}, {}
    data = cards()
    with (STORE / "layers/text/text@247eafe44b02/verse_units.jsonl").open() as f:
        verses = {r["unit_key"]: r["text"] for r in map(json.loads, f)}
    (DEST / "cards.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
    for qid, card in data.items():
        question = questions[qid]
        r = raw[qid]
        sources = [r["sources"][i] for i in r["arms"]["D1"]["ids"]]
        mapping[qid] = {}
        quotes = ["經文摘錄"] + [f"{kin_card.verse_ref(u)}　{verses[u]}" for u in card["units"]]
        inferred = card["rows"] + card["conclusions"]
        for label, lines in (("plain", []), ("rows", card["rows"]), ("infer", inferred),
                             ("quotes", quotes), ("both", quotes + card["rows"]), ("full", quotes + inferred)):
            payload = {**OPTIONS, "messages": build_messages(question, build_context(sources), "\n".join(lines))}
            key = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
            jobs[key] = (qid, payload, sources, question)
            mapping[qid][label] = key
    path = DEST / "arm_keys.json"
    if path.exists():
        for qid, arms in json.loads(path.read_text()).items():
            assert arms.items() <= mapping[qid].items()
    path.write_text(json.dumps(mapping, indent=2))
    answers = DEST / "answers.jsonl"
    if not answers.exists():
        with answers.open("x") as f:
            for line in (OUT / "answers.jsonl").read_text().splitlines():
                if json.loads(line)["key"] in jobs:
                    print(line, file=f)
    await run_jobs(jobs, DEST)


if __name__ == "__main__":
    asyncio.run(main())
