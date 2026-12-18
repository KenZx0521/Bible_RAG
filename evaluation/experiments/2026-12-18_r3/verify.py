"""Replay the frozen December questions against a candidate K4 lexicon.

With --retrieve, run the original retrieval experiment in this process only. The
staging database, vectors and graph are read-only. No answers are generated.
"""

import argparse
import asyncio
import csv
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

from ragcommon import routing
from utils.intent_classifier import classify_intent
from utils.signal_detector import detect_signals

EXPERIMENTS = Path(__file__).resolve().parents[1]
BASE = EXPERIMENTS / "2026-12-17_kg_ablation"
sys.path.insert(0, str(BASE))


def datasets():
    import collect

    metadata = json.loads((BASE / "run.json").read_text())
    gt = collect.load_ground_truth_v2()
    assert gt.sha256 == metadata["gt_v2"] and collect.sha(collect.QUESTIONS) == metadata["v3"]
    v3 = json.loads(collect.QUESTIONS.read_text())["questions"]
    loader = ("import sys,json; sys.path.insert(0, 'evaluation/experiments/2026-11-03_kg_walk_eval'); "
              "from complex_eval import load_questions; print(json.dumps(load_questions()))")
    dev = json.loads(subprocess.check_output(["evaluation/.venv/bin/python", "-B", "-c", loader]))
    return {"gt": {q.question_id: q.question for q in gt.items},
            "v3": {q["id"]: q["question"] for q in v3},
            "dev": {q["qid"]: q["question"] for q in dev}}


def replay(group, questions, original, candidate):
    with (BASE / "scores.csv").open() as stream:
        frozen = {r["qid"]: r["route"] for r in csv.DictReader(stream) if r["dataset"] == group}
    assert questions.keys() == frozen.keys()
    books = {b.full_name: b.book_id for b in candidate.books}
    counts, shifts = Counter(), Counter()
    for qid, question in questions.items():
        refs = classify_intent(question)["verse_refs"]
        before, after = [detect_signals(question, refs, lex, books) for lex in (original, candidate)]
        assert before.route == frozen[qid], qid
        if before.route != after.route:
            assert before.route in ("R4", "R6") and after.route == "R3", qid
            shifts[f"{before.route}->R3"] += 1
        assert before.detected_events == after.detected_events, qid
        counts[after.route] += 1
    assert counts["R3"] > 0
    print(group, "routes", dict(counts), "changes", dict(shifts), flush=True)


async def retrieve(groups, candidate, archive):
    import collect
    from serving import context, graph, startup

    metadata = json.loads((archive / "run.json").read_text())
    assert metadata == json.loads((BASE / "run.json").read_text())
    assert collect.settings.rag_env == "staging" and collect.settings.rag_build_id == metadata["build"]
    assert all(getattr(collect.settings, k) == v for k, v in metadata["config"].items())
    collect.embedder.init_model()
    collect.reranker.init_reranker()
    fingerprints = dict(bge_m3=collect.embedder.get_fingerprint(), reranker=collect.reranker.get_fingerprint())
    assert fingerprints == metadata["encoders"]
    try:
        await startup.run(fingerprints)
        old = context.active()
        assert old.build.build_id == metadata["build"] and (await graph.usable()).ready
        trial = context.make_active(old.build, candidate, old.registry, old.regnal, old.gen, old.kg, old.keywords)
        assert trial.regnal == old.regnal
        context.install(trial, context.handshake())
        for group, questions in groups.items():
            with (archive / f"{group}.jsonl").open() as stream:
                saved = {record["qid"]: record for record in map(json.loads, stream)}
            assert questions.keys() == saved.keys()
            events, changed = 0, 0
            for i, (qid, question) in enumerate(questions.items(), 1):
                item = await collect.retrieve(qid, question, group == "v3")
                previous = saved[qid]
                changed += item["route"] != previous["route"]
                # JSON round trip normalises tuples in the score lists.
                actual = json.loads(json.dumps(item))
                assert actual == {**previous, "route": item["route"]}, (group, qid)
                arm = actual["arms"].get("D1", actual["arms"]["N"])
                events += "event_registry" in arm["strategy"]
                if i % 100 == 0 or i == len(questions):
                    print(group, i, "identical retrievals, rerouted", changed, "event anchors", events, flush=True)
    finally:
        await startup.stop()


def main():
    import collect

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lexicon", type=Path)
    parser.add_argument("--retrieve", type=Path, metavar="ARCHIVE", help="compare with saved raw retrievals")
    args = parser.parse_args()
    original = routing.load_lexicon(collect.STORE / "contracts" / collect.BUILD / "routing_lexicon.json")
    candidate = routing.load_lexicon(args.lexicon)
    print("candidate", collect.sha(args.lexicon), flush=True)
    groups = datasets()
    for group, questions in groups.items():
        replay(group, questions, original, candidate)
    if args.retrieve:
        asyncio.run(retrieve(groups, candidate, args.retrieve))


if __name__ == "__main__":
    main()
