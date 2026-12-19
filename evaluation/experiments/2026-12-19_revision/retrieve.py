"""Read-only staging replay. Install the historical lexicon only in this process."""
import asyncio
import copy
import hashlib
import json
import sys
from pathlib import Path

import collect
from collect import candidates, classify_intent, context, graph, router, settings, startup, walk
from database import postgres
from ragcommon import routing
from reader import existing
from utils.retrieval.pins import cap_book_anchor_entries, fuse_and_rank
from blind import read, lines, HERE, OUT, STORE, save

CURRENT = "b20261218_cea0f690"
ORIGINAL = "b20261103_615c1ceb"
ARCHIVE = collect.OUT
K = 5


async def activate():
    assert settings.rag_env == "staging" and settings.rag_build_id == CURRENT
    a,b = [read(STORE / "releases" / (n + ".json")) for n in (CURRENT, ORIGINAL)]
    assert {k for k,v in a["layers"].items() if b["layers"][k] != v} == {"route", "relations"}
    assert a["contracts"]["regnal_layer.json"] == b["contracts"]["regnal_layer.json"]
    lex = STORE / "contracts" / ORIGINAL / "routing_lexicon.json"
    assert hashlib.sha256(lex.read_bytes()).hexdigest() == b["contracts"][lex.name]
    meta = read(ARCHIVE / "run.json")
    assert all(getattr(settings, k) == v for k, v in meta["config"].items())
    collect.embedder.init_model()
    collect.reranker.init_reranker()
    fp = dict(bge_m3=collect.embedder.get_fingerprint(), reranker=collect.reranker.get_fingerprint())
    assert fp == meta["encoders"]
    await startup.run(fp)
    active = context.active()
    assert active.build.build_id == CURRENT and (await graph.usable()).ready
    trial = context.make_active(active.build, routing.parse_lexicon(read(lex)), active.registry,
                                active.regnal, active.gen, active.kg, active.keywords)
    context.install(trial, context.handshake())
    collect.BUILD = CURRENT


async def compare(q, old):
    active = context.active()
    refs = classify_intent(q)["verse_refs"]
    g = await router._gather(q, refs, active, False, frozenset())
    assert old["route"] == g.route and not g.verse_lookup and not g.errors
    await walk.absorb(g.candidates, walk.walk_weights(old["walk"]["D"]), walk.LABEL, g.errors)
    for c in g.candidates:
        c.setdefault("found_by", candidates.labels_of(c))
    assert not g.errors
    scores = collect.reranker.rerank(q, g.candidates, top_k=len(g.candidates))
    sources, arms = {}, {}

    def store(arm, result):
        arms[arm] = {"ids": [s["id"] for s in result]}
        for c in result:
            item = {key:c.get(key) for key in ("id","kind","book_id","chapter_num","book_name","title",
                                               "verse_range","start_key","end_key","content")}
            assert sources.setdefault(c["id"], item) == item

    async def core(pool, ranked, alpha):
        fusion = router.Fusion(True, alpha)
        result = fuse_and_rank(ranked, len(ranked), alpha)
        if pool.multi_book:
            result = cap_book_anchor_entries(result)
        result = router._pin(result[:K], pool.candidates, router.chapter_targets(refs), pool, K, fusion)
        result = await router._scope_chapters(q, result, pool, refs, K, fusion)
        assert len(result) == K and not pool.errors
        return result

    for prefix, alpha in [("D", 0.3), ("Z", 0.0)]:
        pool = copy.deepcopy(g)
        ranked = sorted(pool.candidates, key=lambda c:c["rerank_score"], reverse=True)
        selected = await core(pool, ranked, alpha)
        if prefix == "D":
            store("core", selected)
        for i, top in enumerate((selected, walk.with_slot(selected, pool.candidates, K))):
            store(prefix+str(i), await collect.finish(q, top, pool, active))
    hits = active.keywords.top(q, 10)
    extra = await postgres.fetch_sources([h.record_id for h in hits if h.kind=="passage"],
                                         [h.record_id for h in hits if h.kind=="chunk"])
    before = {c["id"] for c in scores}
    more = [dict(extra[h.record_id], source_strategy="keyword", weight=0.5, found_by=["keyword"])
            for h in hits if h.record_id not in before]
    pool = copy.deepcopy(g)
    pool.candidates.extend(collect.reranker.rerank(q, more, top_k=len(more)))
    ranked = sorted(pool.candidates, key=lambda c:c["rerank_score"], reverse=True)
    store("bm25", await core(pool, ranked, 0.3))
    return dict(qid=old["qid"], sources=sources, arms=arms,
                pool=[[c["id"], c["rerank_score"], c.get("weight"), c["source_strategy"]]
                      for c in pool.candidates], added=len(more))


async def main(name):
    directory = OUT / name
    directory.mkdir(exist_ok=True, parents=True)
    if name == "pilot":
        frozen = read(HERE / "pilot.json")
        questions = {r["qid"]:r["question"] for r in frozen}
        assert len(questions) == len(frozen)
        save(directory / "freeze.json", {file.name:hashlib.sha256(file.read_bytes()).hexdigest()
                                       for file in [HERE / "pilot.json", HERE / "design.md", HERE / "components.md",
                                                    HERE / "run_revision.py", Path(__file__)]})
    else:
        assert name == "components"
        questions = existing()
        saved = {r["qid"]:r for r in lines(ARCHIVE / "v3.jsonl")}
    path = directory / "sources.jsonl"
    done = {r["qid"] for r in lines(path)} if path.exists() else set()
    try:
        await activate()
        for k, q in questions.items():
            if k in done:
                continue
            if name == "pilot":
                row = await collect.retrieve(k, q, True)
            else:
                row = await compare(q, saved[k])
                for arm in ("D0","D1"):
                    if row["arms"][arm]["ids"] != saved[k]["arms"][arm]["ids"]:
                        print("Drift", k, arm)
            with path.open("a") as f:
                print(json.dumps(row, ensure_ascii=False), file=f)
            done.add(k)
            if len(done) % 10 == 0:
                print(len(done))
        assert done == questions.keys()
        print("Done", len(done))
    finally:
        await startup.stop()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
