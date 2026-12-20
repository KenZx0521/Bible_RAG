"""Staging query handler. Only the question is passed to the two policies."""
import asyncio
from pathlib import Path
import shutil

from panel import engine, run, OUT as PREVIOUS

HERE = Path(__file__).resolve().parent
OUT = Path("evaluation/results_selective_review_20261220")


async def paired(http, part, arms):
    async def one(key, question):
        req = engine.QueryRequest(
            question=question, top_k=5, use_graph=True, graph_strategies=engine.STRATEGIES,
            use_keyword_slot=True, fusion_alpha=.3, include_context=True, use_r3_evidence=True,
            use_entity_resolution=True, use_subquestion_check=True, use_selective_review=arm == "candidate")
        response = await engine.rag_query(req)
        assert response.sources and not response.retrieval_stats.strategy_errors
        assert response.answer and "生成回答時發生錯誤" not in response.answer
        row = dict(question=question, calls=engine.CURRENT.get(), **response.model_dump(mode="json", exclude_none=True))
        audit = row["retrieval_stats"].get("evidence_review", {})
        assert audit.get("status") != "unavailable", key
        if arm == "candidate" or key.startswith("P"):
            previous = OUT / "base" if arm == "candidate" else PREVIOUS / "candidate"
            old = engine.read(previous / (key + ".json"))
            assert [(s["id"], s["context"]) for s in row["sources"]] == [(s["id"], s["context"]) for s in old["sources"]], key
            old_audit = old["retrieval_stats"].get("evidence_review", {})
            assert audit.get("draft_sha", engine.digest(row["answer"])) == old_audit.get("draft_sha", engine.digest(old["answer"])), key
            assert old["calls"][:len(row["calls"])] == row["calls"], key
            assert len(row["calls"]) - audit.get("calls", 0) == len(old["calls"]) - old_audit.get("calls", 0)
            if arm == "base":
                assert row["answer"] == old["answer"] and old_audit == audit, key
        print(arm, key, audit.get("status"), flush=True)
        return row
    for arm in arms:
        await run(http, part, [arm], replay_one=one)


if __name__ == "__main__":
    cache = OUT / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    old_rows = engine.read(HERE.parent / "2026-12-20_evidence_review/panel.json")
    # Reuse only past prompts of the already seen P questions.
    for qid, *_ in old_rows:
        for key in engine.read(PREVIOUS / "candidate" / (qid + ".json"))["calls"]:
            path = PREVIOUS / "cache" / (key + ".json")
            if not (cache / path.name).exists():
                shutil.copyfile(path, cache / path.name)
    rows = old_rows + engine.read(HERE / "panel.json")
    questions = {r[0]: r[2] for r in rows}
    assert len(set(questions.values())) == len(questions) == 46
    engine.questions = lambda _: questions
    engine.OUT, engine.run = OUT, paired
    asyncio.run(engine.main("holdout", ["base", "candidate"]))
