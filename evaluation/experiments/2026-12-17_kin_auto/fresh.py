"""A small text-derived functional check, independent of graph coverage. Freeze before generation."""
import hashlib
import json
import random
import re
from collections import defaultdict
from pathlib import Path

from reader import HERE, ROOT, TEXT, V3, load

SEED = 20261217


def manifest():
    files = ["reader.py", "family.py", "overlay.txt", "solve.py", "batch.py", "fresh.py", "design.md"]
    return {f: hashlib.sha256((HERE / f).read_bytes()).hexdigest() for f in files}


def build():
    import sys
    sys.path.insert(0, str(HERE.parent / "2026-11-03_kg_walk_eval"))
    import complex_eval
    # Exclude every surface seen in the V3 / other development questions or V3 explanations.
    seen = [r["question"] + r["answer"] for r in json.loads(V3.read_text())["questions"]]
    seen += [r["question"] + "".join(r["points"]) for r in complex_eval.load_questions()]
    seen += [r["question"] for r in json.loads(Path("ground_truth.v2.json").read_text())["questions"]]
    # Exclusions only. Generation and gold come from the text, not edge records or graph status.
    edits = (HERE / "overlay.txt").read_text()
    from reader import GRAPH
    forbidden = {s for r in load(GRAPH / "kg_nodes.jsonl") if r["kind"] == "Person" and r["id"] in edits
                 for s in r["props"]["surfaces"]}
    forbidden.update(l.split()[2] for l in edits.splitlines() if l.startswith("new "))
    seen_text = "\n".join(seen)
    units = {r["unit_key"]: r["text"] for r in load(TEXT / "verse_units.jsonl") if r["book_id"] == "1ch"}
    body = defaultdict(list)
    for t in load(TEXT / "name_spans.jsonl"):
        if t["container_id"] in units and t["region"] == "body" and not t["merge_group"]:
            body[t["container_id"]].append(t)
    relations = []
    for u, text in units.items():
        ts = sorted(body[u], key=lambda r: r["start"])
        for a, b in zip(ts, ts[1:]):
            gap = text[a["end"]:b["start"]]
            if gap == "的兒子是":
                rel = (a["surface"], b["surface"])
            elif gap == "是" and text[b["end"]:].startswith("的兒子"):
                rel = (b["surface"], a["surface"])
            else:
                continue
            relations.append((u, *rel))
    parents = defaultdict(set)
    for _, a, b in relations:
        parents[b].add(a)
    groups = []
    for i in range(len(relations) - 2):
        triple = relations[i:i+3]
        if triple[0][1] == triple[1][2]:
            triple = triple[::-1]
        (v, x, a), (w, middle, b), (u, last, c) = triple
        if a != middle or b != last or len({x, a, b, c}) != 4:
            continue
        if len({k.rsplit(".", 1)[0] for k in (v, w, u)}) != 1:
            continue
        positions = [int(k.split(".")[-1]) for k in (v, w, u)]
        if max(positions) - min(positions) > 2:
            continue
        if any(n in seen_text or n in forbidden or len(n) < 2 or len(parents[n]) != 1 for n in (a, b, c)):
            continue
        groups.append((v, w, u, x, a, b, c))
    random.Random(SEED).shuffle(groups)
    selected, locked = [], set()
    for v, w, u, x, a, b, c in groups:
        if locked.intersection((x, a, b, c)):
            continue
        locked.update((x, a, b, c))
        selected.append((v, w, u, x, a, b, c))
        if len(selected) == 12:
            break
    questions, truth = {}, {}
    for i, (v, w, u, x, a, b, c) in enumerate(selected, 1):
        fam = f"F{i:02d}"
        first, second = (a, c) if i % 2 else (c, a)
        questions[fam + "a"] = f"根據歷代志上的家譜，{c}的祖父叫甚麼名字？"
        questions[fam + "b"] = f"依歷代志上的家譜，{first}和{second}是甚麼親屬關係？請指出誰是祖父、誰是孫子。"
        truth[fam] = {"units": [v, w, u], "names": [x, a, b, c]}
    assert questions
    ROOT.mkdir(exist_ok=True, parents=True)
    print("Disjoint triples", len(selected), "eligible", len(groups))
    for filename, obj in [("frozen", manifest()), ("fresh_questions", questions), ("fresh_truth", truth)]:
        p = ROOT / (filename + ".json")
        if p.exists():
            assert json.loads(p.read_text()) == obj
        else:
            p.write_text(json.dumps(obj, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    build()
