"""Retrieve fresh questions with the same verified models as the walk experiment."""
import asyncio
import json

from collect import BUILD, embedder, graph, reranker, retrieve, settings, startup
from fresh import manifest
from reader import PREVIOUS, ROOT, read_questions


async def main():
    assert settings.rag_env == "staging" and settings.rag_build_id == BUILD
    assert manifest() == json.loads((ROOT / "frozen.json").read_text())
    embedder.init_model()
    reranker.init_reranker()
    fp = dict(bge_m3=embedder.get_fingerprint(), reranker=reranker.get_fingerprint())
    assert fp == json.loads((PREVIOUS / "run.json").read_text())["encoders"]
    try:
        await startup.run(fp)
        assert (await graph.usable()).ready
        results = []
        for k, question in read_questions("fresh").items():
            item = await retrieve(k, question, True)
            results.append(json.dumps(item, ensure_ascii=False))
        path = ROOT / "fresh.jsonl"
        path.write_text("\n".join(results) + "\n")
        print("Retrieved", len(results))
    finally:
        await startup.stop()


if __name__ == "__main__":
    asyncio.run(main())
