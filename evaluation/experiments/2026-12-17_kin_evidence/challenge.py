"""Freeze before sampling, then collect new chains independently from verse text."""
import asyncio
from collections import defaultdict
import json
import os
from pathlib import Path
import random
import re
import subprocess
import sys

from reader import GRAPH, ROOT
from reader import PREVIOUS, TEXT, V3, load
from run import HERE, OUT, manifest

SOURCE = OUT / "challenge_input"
BOOKS = {"luk": "路加福音", "1ch": "歷代志上", "neh": "尼希米記", "ezr": "以斯拉記"}
REVERSE = re.compile(r"(?:^|[。；，])([\u4e00-\u9fff‧]{2,6})是([\u4e00-\u9fff‧]{2,6})的兒子(?=[。；，])")
FORWARD = re.compile(r"(?:^|[。；，])([\u4e00-\u9fff‧]{2,6})的兒子是([\u4e00-\u9fff‧]{2,6})(?=[。；，])")


def save(path, obj):
    if path.exists():
        assert json.loads(path.read_text()) == obj
    else:
        path.write_text(json.dumps(obj, ensure_ascii=False, indent=2))


def exclusions():
    # Only for defining the sample. Never used to construct edges or rank answers.
    seen = [q["question"] + q["answer"] for q in json.loads(V3.read_text())["questions"]]
    seen += [q["question"] for q in json.loads(Path("ground_truth.v2.json").read_text())["questions"]]
    seen += [n for row in json.loads((ROOT / "fresh_truth.json").read_text()).values() for n in row["names"]]
    previous = HERE.parent / "2026-12-17_kin_auto"
    edits = (previous / "overlay.txt").read_text()
    seen += [n for r in load(GRAPH / "kg_nodes.jsonl") if r["kind"] == "Person" and r["id"] in edits
             for n in r["props"]["surfaces"]]
    seen += [line.split()[2] for line in edits.splitlines() if line.startswith("new ")]
    old = HERE.parent / "2026-11-03_kg_walk_eval"
    command = (f"import sys, json; sys.path.insert(0, {str(old)!r}); from complex_eval import load_questions; "
               "print(json.dumps([q['question']+''.join(q['points']) for q in load_questions()]))")
    seen += json.loads(subprocess.check_output(["evaluation/.venv/bin/python", "-c", command]))
    return "\n".join(seen)


def sample():
    SOURCE.mkdir(parents=True, exist_ok=True)
    save(OUT / "freeze.json", manifest())
    excluded = exclusions()
    spans = defaultdict(set)
    for r in load(TEXT / "name_spans.jsonl"):
        if r["region"] == "body":
            spans[r["container_id"]].add(r["surface"])
    # The grandfather must also be explicitly someone's son. Group by chapter.
    parents = defaultdict(lambda: defaultdict(set))
    for r in load(TEXT / "verse_units.jsonl"):
        if r["book_id"] not in BOOKS:
            continue
        u = r["unit_key"]
        for pattern in (REVERSE, FORWARD):
            for m in pattern.finditer(r["text"]):
                names = m.groups()
                if not set(names) <= spans[u]:
                    continue
                child, parent = names if pattern == REVERSE else names[::-1]
                parents[u.rsplit(".", 1)[0]][child].add((parent, u))
    candidates = []
    for chapter, pairs in parents.items():
        for child in sorted(pairs):
            seq, units = [child], []
            for _ in range(3):
                options = pairs.get(seq[-1], set())
                if len(options) != 1:
                    break
                parent, unit = next(iter(options))
                seq.append(parent)
                units.append(unit)
            if len(set(seq)) != 4 or any(n in excluded for n in seq[:3]):
                continue
            verses = [int(u.split(".")[-1].split("-")[0]) for u in units]
            if max(verses) - min(verses) <= 2:
                candidates.append((chapter, seq, units))
    random.Random(20261217).shuffle(candidates)
    used, questions, truth = set(), {}, {}
    for chapter, seq, units in candidates:
        if set(seq) & used:
            continue
        used.update(seq)
        kid, father, grand, _ = seq
        i = len(truth) + 1
        group = f"C{i:02d}"
        title, num = chapter.split(".")
        source = f"{BOOKS[title]}第{num}章"
        a, b = (kid, grand) if i % 2 else (grand, kid)
        questions[group + "a"] = f"按照{source}的家譜，{kid}的祖父叫甚麼名字？"
        questions[group + "b"] = f"根據{source}的家譜，{a}和{b}是甚麼親屬關係？誰是祖父、誰是孫子？"
        truth[group] = dict(names=seq, units=units)
    print("eligible", len(candidates), "sample", len(truth))
    assert questions
    save(SOURCE / "fresh_questions.json", questions)
    save(OUT / "truth.json", truth)


async def collect():
    from collect_fresh import BUILD, embedder, graph, reranker, retrieve, settings, startup

    assert settings.rag_env == "staging" and settings.rag_build_id == BUILD
    assert manifest() == json.loads((OUT / "freeze.json").read_text())
    path = SOURCE / "fresh.jsonl"
    questions = json.loads((SOURCE / "fresh_questions.json").read_text())
    if not path.exists():
        embedder.init_model()
        reranker.init_reranker()
        fp = dict(bge_m3=embedder.get_fingerprint(), reranker=reranker.get_fingerprint())
        assert fp == json.loads((PREVIOUS / "run.json").read_text())["encoders"]
        try:
            await startup.run(fp)
            assert (await graph.usable()).ready
            rows = [await retrieve(k, q, True) for k, q in questions.items()]
            path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        finally:
            await startup.stop()
    script = HERE.parent / "2026-12-17_kin_auto/reader.py"
    subprocess.run([sys.executable, str(script), "fresh"], check=True, env=dict(os.environ, AUTO_DIR=str(SOURCE)))


if __name__ == "__main__":
    if sys.argv[1:] == ["collect"]:
        asyncio.run(collect())
    else:
        sample()
