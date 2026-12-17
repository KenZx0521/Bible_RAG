"""Replay the last-slot decision on cached GT v2 candidates. No model or database calls.

From the repository root, use PYTHONPATH=packages:backend:evaluation backend/.venv/bin/python
followed by this script. Requires the archived pools and r15 run under RAG_STORE.
"""
import json
import os
import re
from collections import Counter
from pathlib import Path

import numpy as np
from ragcommon import books
from src.models import SourceInfo
from src.gt_v2 import load_ground_truth_v2
from src.slot_coverage import build_ruler
from utils.retrieval import candidates, event_registry, graph_walk, pins

STORE = Path(os.environ.get("RAG_STORE", "/mnt/ollama-data/bible_rag_store"))
REPORTS = STORE / "reports"
BUILD = "b20261103_615c1ceb"
CONTRACT = STORE / "contracts" / BUILD
truth = load_ground_truth_v2()
ruler = build_ruler(truth.slot_universe, BUILD, CONTRACT)
events = {e.id: e for e in event_registry.parse_registry(json.loads((CONTRACT / "event_registry.json").read_text()))}
layer = json.loads((STORE / "releases" / f"{BUILD}.json").read_text())["layers"]["graph"]
nodes = STORE / "layers/graph" / layer / "kg_nodes.jsonl"
passages = {n["id"]: dict(n["props"], id=n["id"], chapter_num=n["props"]["chapter"])
            for n in map(json.loads, nodes.read_text().splitlines()) if n["kind"] == "Passage"}


def ids(items):
    return [item["id"] for item in items]


def before_slot(row):
    # Hold the recorded candidate pool and cross-encoder scores fixed, including kinship evidence.
    blocks = [c for c in row["ranked"] if c["source_strategy"] == "chapter_block"]
    blocked = {(b["book_id"], b["chapter_num"]) for b in blocks}
    targets = []
    for ref in row["refs"]:
        book, chapter = re.fullmatch(r"(.+?)([0-9]+)", ref).groups()
        target = (books.lookup_name(book).book_id, int(chapter))
        if target not in blocked:
            targets.append(target)
    pool = [c for c in row["pool"] if (c["book_id"], c["chapter_num"]) not in blocked]
    scored = sorted(pool, key=lambda c: c["rerank_score"], reverse=True)
    ranked = pins.fuse_and_rank(scored, len(scored), row["stats"]["fusion_alpha"])
    multi = row["route"] == "R5"
    if multi:
        ranked = pins.cap_book_anchor_entries(ranked)
    k = 5 - len(blocks)
    ranked = pins.pin_chapters(ranked[:k], pool, targets, k, score_key="fused_score")
    return blocks + pins.pin_book_anchor_candidates(
        ranked, pool, k, score_key="fused_score", book_gate=multi,
        present_books=[b["book_id"] for b in blocks])


def append_slots(row, core):
    fired = [events[i] for i in row["stats"]["event_registry_events"]]
    held = [p for s in core for p in candidates.passage_ids(s)]
    picks = event_registry.select_aux_anchors(fired, held, 1) if len(core) == 5 else []
    result = core + [passages[p] for _, p in picks]
    for hit in row["bm25"]:
        if not any(candidates.shares_verse(hit, s) for s in result):
            return result + [hit]
    return result


def vrec(sources, item):
    infos = [SourceInfo(id=s["id"], book="", start_key=s["start_key"], end_key=s["end_key"])
             for s in sources]
    return ruler.verse_metrics(item, infos)[0]


def main():
    gt = {q.question_id: q for q in truth.items}
    responses = REPORTS / "m2_m3_r15_20261214/G/raw_responses.json"
    live = {r["question_id"]: r for r in json.loads(responses.read_text())}
    archive = REPORTS / "joint_select_20261111/prodpool/pools.jsonl"
    rows = {r["qid"]: r for r in map(json.loads, archive.read_text().splitlines()) if r["qid"] in gt}
    assert rows.keys() == gt.keys() == live.keys() and len(gt) == 500
    values = []
    changed, routes, trace = 0, Counter(), Counter()
    for qid, item in gt.items():
        row = rows[qid]
        assert live[qid]["question"] == item.question
        assert ids(row["sources"]) == ids(live[qid]["sources"])
        assert row["route"] == live[qid]["route_used"]
        on = off = row["sources"]
        if row["route"] not in ("R1", "R2"):
            assert not row["stats"]["graph_walk"]["skip_reason"]
            raw = before_slot(row)
            selected = graph_walk.with_slot(raw, row["pool"], 5)
            on, off = append_slots(row, selected), append_slots(row, raw)
            assert ids(on) == ids(row["sources"]), (qid, ids(on), ids(row["sources"]))
            if qid in ("GENERAL_BIBLE_QUESTION_003", "PERSON_QUESTION_081"):
                print(qid, item.question, "on", ids(on), "off", ids(off))
            changed += ids(on) != ids(off)
            routes[row["route"]] += 1
            injected = any(s["strategy"] == "graph_walk" for s in row["sources"])
            trace[injected, ids(on) != ids(off)] += 1
        values.append([vrec(items, item) for items in (on, off)])
    delta = np.array([float(a - b) for a, b in values])
    rng = np.random.default_rng(20261217)
    boots = rng.choice(delta, size=(10000, len(delta))).mean(axis=1)
    print("All routes", Counter(r["route"] for r in rows.values()))
    print("Routed, changed, (walk-only source, changed)", routes, changed, trace)
    print("GT500 slot on/off", np.mean(np.array(values, float), axis=0))
    print("Delta, paired 95% CI, wins/losses/ties", delta.mean(), np.quantile(boots, [.025, .975]),
          sum(delta > 0), sum(delta < 0), sum(delta == 0))
    print("By question type", Counter((q.question_type, int(np.sign(d))) for q, d in zip(gt.values(), delta) if d))
    print("Altered gold recall", [(q, round(float(d), 3)) for q, d in zip(gt, delta) if d])


if __name__ == "__main__":
    main()
