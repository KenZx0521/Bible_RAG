"""Exercise the query handler on staging with a shared cache for identical calls."""
import asyncio
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "2026-12-19_grounding"))
import run as engine

OUT = Path("evaluation/results_evidence_review_20261220")
run = engine.run


async def matched(http, part, arms):
    async def one(key, question):
        enabled = arm == "candidate"
        req = engine.QueryRequest(
            question=question, top_k=5, use_graph=True, graph_strategies=engine.STRATEGIES,
            use_keyword_slot=True, fusion_alpha=.3, include_context=True, use_r3_evidence=True,
            use_entity_resolution=enabled, use_subquestion_check=enabled)
        response = await engine.rag_query(req)
        assert response.sources and not response.retrieval_stats.strategy_errors
        assert response.answer and "生成回答時發生錯誤" not in response.answer
        row = dict(question=question, calls=engine.CURRENT.get(), **response.model_dump(mode="json", exclude_none=True))
        if enabled:
            old = engine.read(OUT / "base" / (key + ".json"))
            assert [s["context"] for s in row["sources"]] == [s["context"] for s in old["sources"]]
            audit = row["retrieval_stats"].get("evidence_review", {})
            assert row["calls"][:len(old["calls"])] == old["calls"]
            assert audit.get("draft_sha", engine.digest(row["answer"])) == engine.digest(old["answer"])
            assert (row["answer"] != old["answer"]) == (audit.get("status") == "corrected")
            print(key, audit.get("status"), flush=True)
        return row
    for arm in arms:
        await run(http, part, [arm], replay_one=one)


if __name__ == "__main__":
    panel = engine.read(HERE / "panel.json")
    questions = {r[0]: r[2] for r in panel}
    assert len(questions) == len(panel) == 16
    engine.questions = lambda _: questions
    engine.OUT, engine.run = OUT, matched
    arms = ["base"] if sys.argv[1] == "base" else ["base", "candidate"]
    asyncio.run(engine.main("holdout", arms))
