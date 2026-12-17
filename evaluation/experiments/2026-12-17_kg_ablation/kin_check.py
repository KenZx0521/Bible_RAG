"""Audit named relation patterns supplied from the references. No question understanding or generation."""
import csv
import itertools
import json
import os
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
STORE = Path(os.getenv("RAG_STORE", "/mnt/ollama-data/bible_rag_store"))
BUILD = "b20261103_615c1ceb"


def read_graph():
    layer = json.loads((STORE / "releases" / f"{BUILD}.json").read_text())["layers"]["graph"]
    assert layer == "graph@46c0eefacbf2"
    folder = STORE / "layers/graph" / layer
    with (folder / "kg_nodes.jsonl").open() as f:
        people = {n["id"]: n["props"] for n in map(json.loads, f) if n["kind"] == "Person"}
    edges = defaultdict(dict)
    children = defaultdict(set)
    with (folder / "kg_edges.jsonl").open() as f:
        for edge in map(json.loads, f):
            op = {"PARENT_OF": ">", "SIBLING_OF": "~", "SPOUSE_OF": "="}.get(edge["type"])
            if not op:
                continue
            a, b = edge["src"], edge["dst"]
            units = edge["props"]["evidence_units"]
            if not units:
                continue
            edges[op][a, b] = ",".join(units)
            if op == ">":
                children[a].add(b)
            else:
                edges[op][b, a] = edges[op][a, b]
    # One parent in common is enough here. No inference of sex, age or full sibling status.
    for p, kids in sorted(children.items(), key=lambda kv: (people[kv[0]]["kin_conflict"], kv[0])):
        for a, b in itertools.permutations(sorted(kids), 2):
            if p not in (a, b):
                evidence = f'{p}({edges[">"][p, a]}+{edges[">"][p, b]})'
                edges["~"].setdefault((a, b), evidence)
    return people, edges


def audit(people, edges, patterns):
    by_surface = defaultdict(set)
    for pid, person in people.items():
        for surface in person["surfaces"]:
            by_surface[surface].add(pid)

    def matches(term):
        return set().union(*(by_surface[name] for name in term.split(":")[0].split("/")))

    missing = []
    bindings = [({}, [])]
    for pat in patterns:
        x, op, y = re.split("([>~=])", pat)
        pairs = [(a, b) for a, b in itertools.product(sorted(matches(x)), sorted(matches(y)))
                 if a != b and (a, b) in edges[op]]
        if not pairs:
            missing.append(pat)
        joined = []
        for bound, evidence in bindings:
            for a, b in pairs:
                if bound.get(x, a) != a or bound.get(y, b) != b:
                    continue
                assignment = {**bound, x: a, y: b}
                if len(set(assignment.values())) == len(assignment):
                    joined.append((assignment, evidence + [edges[op][a, b]]))
        bindings = joined
    if not bindings:
        return ("missing", " ".join(missing), "", "") if missing else ("split", "", "", "")
    proof = []
    for bound, evidence in bindings:
        conflicts = [k for k, p in bound.items() if people[p]["kin_conflict"]]
        proof.append((len(conflicts), " ".join(bound.values()), " ".join(evidence)))
    _, ids, sources = min(proof)
    return "match", str(len(bindings)), ids, sources


def main():
    people, edges = read_graph()
    items = json.loads((STORE / "reports/complex_v3_20261206/final/questions_v3.json").read_text())["questions"]
    expected = {q["id"] for q in items if q["category"] == "KIN"}
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(["qid", "status", "missing_or_count_or_reason", "example_ids", "evidence"])
    counts = Counter()
    for line in (HERE / "kin_patterns.txt").read_text().splitlines():
        suffix, *patterns = line.split()
        qid = "V3_KIN_" + suffix
        expected.remove(qid)
        result = (("skip", patterns[1], "", "") if patterns[0] == "-" else audit(people, edges, patterns))
        writer.writerow([qid, *(value or "-" for value in result)])
        counts[result[0]] += 1
    assert not expected
    print(dict(counts), file=sys.stderr)


if __name__ == "__main__":
    main()
