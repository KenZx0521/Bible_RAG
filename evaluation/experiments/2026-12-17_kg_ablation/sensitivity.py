"""Post-hoc replication on the 113 previously studied development questions."""
import asyncio
import json
import subprocess

from collect import BUILD, OUT, embedder, graph, reranker, retrieve, settings, startup

async def run():
    assert settings.rag_env == "staging" and settings.rag_build_id == BUILD
    # The original loader needs the evaluation venv, the retriever needs the backend venv.
    loader = ("import sys,json; sys.path.insert(0, 'evaluation/experiments/2026-11-03_kg_walk_eval'); "
              "from complex_eval import load_questions; print(json.dumps(load_questions()))")
    questions = json.loads(subprocess.check_output(["evaluation/.venv/bin/python", "-c", loader]))
    assert len({q["qid"] for q in questions}) == 113
    embedder.init_model()
    reranker.init_reranker()
    fp = dict(bge_m3=embedder.get_fingerprint(), reranker=reranker.get_fingerprint())
    assert fp == json.loads((OUT / "run.json").read_text())["encoders"]
    try:
        await startup.run(fp)
        assert (await graph.usable()).ready
        with (OUT / "dev.jsonl").open("w") as output:
            for i, q in enumerate(questions, 1):
                item = await retrieve(q["qid"], q["question"], False)
                print(json.dumps(item, ensure_ascii=False), file=output, flush=True)
                if i % 25 == 0 or i == len(questions):
                    print("Development", i)
    finally:
        await startup.stop()


if __name__ == "__main__":
    asyncio.run(run())
