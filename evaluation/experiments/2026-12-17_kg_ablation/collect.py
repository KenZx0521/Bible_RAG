"""Run local, card-free retrieval ablations. Use the backend environment and staging data."""
import asyncio
import copy
import hashlib
import json
import os
import time
from pathlib import Path

import torch
from config import settings
from database import neo4j_db
from serving import context, graph, startup
from src.gt_v2 import load_ground_truth_v2
from utils import embedder, generator, reranker
from utils.intent_classifier import classify_intent
from utils.retrieval import candidates, graph_stage, graph_walk as walk, keyword_slot, router

BUILD = "b20261103_615c1ceb"
STORE = Path(os.getenv("RAG_STORE", "/mnt/ollama-data/bible_rag_store"))
QUESTIONS = STORE / "reports/complex_v3_20261206/final/questions_v3.json"
OUT = Path(os.getenv("ABLATION_DIR", "evaluation/results_kg_ablation_20261217"))
K = 5


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


async def expand(text, pool, active):
    """Share the first round. PARALLEL contributes a separate additive score in WALK_ROUND."""
    names = walk.seed_names(text, active.lexicon)
    seeds = walk.seed_passages(pool)
    db = neo4j_db.Reads(BUILD)
    literal = await walk._round(db, (), names, ()) if names else {"hits": []}
    first = await walk._round(db, seeds, names, seeds)
    augmented = walk._first_round_scores(first)
    next_seeds = walk._normalized(augmented)
    second = await walk._round(db, next_seeds, (), ()) if next_seeds else None
    variants = {"L": dict(literal["hits"]), "B": dict(first["hits"]),
                "A": augmented, "D": walk._final_scores(augmented, second)}
    return {key: walk._best(scores, settings.walk_k) for key, scores in variants.items()}


async def finish(text, ranked, gathered, active):
    if gathered.route in router._EVENT_REGISTRY_ROUTES and len(ranked) >= K:
        aux, _ = await router._append_event_registry(
            text, ranked, gathered, settings.rag_event_registry_slots, active)
        ranked = ranked + aux
    slot = await keyword_slot.pick(text, ranked, active.keywords)
    if slot.error or gathered.errors:
        raise RuntimeError((slot.error, gathered.errors))
    return ranked + ([slot.candidate] if slot.candidate else [])


async def retrieve(qid, text, v3):
    active = context.active()
    refs = classify_intent(text)["verse_refs"]
    base = await router._gather(text, refs, active, False, frozenset())
    eligible = base.route in graph_stage.ROUTES
    if base.errors:
        raise RuntimeError(base.errors)
    variants = await expand(text, base.candidates, active) if eligible else {}
    sources, arms, cache = {}, {}, {}
    fusion = router.Fusion(True, settings.rag_rank_fusion_alpha)
    for label, passages in {"N": [], **variants}.items():
        g = copy.deepcopy(base)
        if passages:
            await walk.absorb(g.candidates, walk.walk_weights(passages), walk.LABEL, g.errors)
        for c in g.candidates:
            c.setdefault("found_by", candidates.labels_of(c))
        ranked = await router._rank(text, g, K, fusion)
        ranked = router._pin(ranked, g.candidates, router.chapter_targets(refs), g, K, fusion)
        ranked = await router._scope_chapters(text, ranked, g, refs, K, fusion)
        if g.errors:
            raise RuntimeError(g.errors)
        selections = {"N": ranked} if label == "N" else {
            label + "0": ranked, label + "1": walk.with_slot(ranked, g.candidates, K)}
        for arm, core in selections.items():
            key = tuple(c["id"] for c in core)
            if key not in cache:
                cache[key] = await finish(text, core, g, active)
            final = core + cache[key][len(core):]
            for c in final:
                fields = ("id", "kind", "book_id", "chapter_num", "book_name", "title",
                          "verse_range", "start_key", "end_key")
                obj = {field: c.get(field) for field in fields}
                if v3:
                    obj["content"] = c["content"]
                if sources.setdefault(c["id"], obj) != obj:
                    raise ValueError((qid, c["id"], "source content mismatch"))
            arms[arm] = {"ids": [c["id"] for c in final], "k": len(core),
                         "chars": len(generator.build_context(final)),
                         "strategy": [c["source_strategy"] for c in final],
                         "scores": [c.get("rerank_score") for c in core],
                         "found_by": [c.get("found_by") for c in core]}
    return {"qid": qid, "route": base.route, "walk": variants, "arms": arms, "sources": sources}


async def run():
    if settings.rag_env != "staging" or settings.rag_build_id != BUILD:
        raise ValueError("Use staging and the specified build.")
    gt = load_ground_truth_v2()
    v3 = json.loads(QUESTIONS.read_text())["questions"]
    assert len(gt.items) == 500 and len(v3) == 154
    embedder.init_model()
    reranker.init_reranker()
    fp = dict(bge_m3=embedder.get_fingerprint(), reranker=reranker.get_fingerprint())
    await startup.run(fp)
    assert context.active().build.build_id == BUILD and (await graph.usable()).ready
    assert settings.walk_k == 10 and settings.rag_rank_fusion_alpha == 0.3
    OUT.mkdir(exist_ok=True, parents=True)
    metadata = {"build": BUILD, "v3": sha(QUESTIONS), "gt_v2": gt.sha256,
                "collect": sha(Path(__file__)), "design": sha(Path(__file__).with_name("design.md")),
                "torch": str(torch.__version__), "device": embedder.get_device(), "encoders": fp,
                "config": {k: val for k, val in settings.model_dump().items()
                           if k.startswith("walk_") or k in ("semantic_search_top_k", "rag_rank_fusion_alpha",
                                                           "rag_event_registry_slots")}}
    meta = OUT / "run.json"
    if meta.exists():
        assert json.loads(meta.read_text()) == metadata
    else:
        meta.write_text(json.dumps(metadata, indent=2))
    print("Ready", BUILD, embedder.get_device(), OUT)
    for group, questions in (("v3", [(q["id"], q["question"]) for q in v3]),
                             ("gt", [(q.question_id, q.question) for q in gt.items])):
        destination = OUT / f"{group}.jsonl"
        have = {json.loads(line)["qid"] for line in destination.read_text().splitlines()} if destination.exists() else set()
        started = time.monotonic()
        with destination.open("a") as output:
            for i, (qid, text) in enumerate(questions, 1):
                if qid in have:
                    continue
                for attempt in range(3):
                    try:
                        item = await retrieve(qid, text, group == "v3")
                        break
                    except neo4j_db.Skipped as exc:
                        if attempt == 2:
                            raise
                        print("Retry", qid, exc.reason)
                        await asyncio.sleep(31)
                print(json.dumps(item, ensure_ascii=False, separators=(",", ":")), file=output, flush=True)
                if i == 1 or not i % 25 or i == len(questions):
                    print(group, i, round(time.monotonic()-started, 2), "s", flush=True)


async def main():
    try:
        await run()
    finally:
        await startup.stop()


if __name__ == "__main__":
    asyncio.run(main())
