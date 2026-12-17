"""Generate the prespecified V3 diagnostic answers on localhost. No external judge or prompts with gold."""
import asyncio
import argparse
import hashlib
import json
import os
import random
import time
from pathlib import Path

import httpx
from utils.citations import fix_block_chapters
from utils.generator import build_messages, build_context

OUT = Path(os.getenv("ABLATION_DIR", "evaluation/results_kg_ablation_20261217"))
STORE = Path(os.getenv("RAG_STORE", "/mnt/ollama-data/bible_rag_store"))
URL = "http://127.0.0.1:8010/v1"
MODEL = "google/gemma-4-E4B-it"
SEED = 20261217
OPTIONS = {"model": MODEL, "temperature": 0, "seed": SEED, "max_tokens": 10000,
           "chat_template_kwargs": {"enable_thinking": True}}


def prepare(extend, rounds):
    ids = set(json.loads((OUT / "diagnostic.json").read_text()))
    extra = set(json.loads((OUT / "exploratory.json").read_text())) if extend else set()
    second = set(json.loads((OUT / "second.json").read_text())) if rounds else set()
    qs = STORE / "reports/complex_v3_20261206/final/questions_v3.json"
    questions = {q["id"]: q["question"] for q in json.loads(qs.read_text())["questions"]}
    rows = {r["qid"]: r for r in map(json.loads, (OUT / "v3.jsonl").read_text().splitlines())}
    jobs, mapping = {}, {}
    for k in sorted(ids | extra | second):
        r = rows[k]
        mapping[k] = {}
        arms = ["N", "D1"] if k in ids | extra else ["D1"]
        if k in ids:
            arms += ["D0", "A1"]
        if extend and k in ids | extra:
            arms += ["L0", "L1"]
        if k in second and "A1" not in arms:
            arms += ["A1"]
        for a in arms:
            sources = [r["sources"][i] for i in r["arms"][a]["ids"]]
            messages = build_messages(questions[k], build_context(sources))
            payload = {**OPTIONS, "messages": messages}
            key = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
            mapping[k][a] = key
            jobs[key] = (k, payload, sources, questions[k])
    path = OUT / "arm_keys.json"
    if path.exists():
        for qid, arms in json.loads(path.read_text()).items():
            if not arms.items() <= mapping.get(qid, {}).items():
                raise ValueError("Use the same options or a superset to resume this run.")
    path.write_text(json.dumps(mapping, indent=2))
    return jobs


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--extend", action="store_true", help="Add exploratory literal-name comparisons")
    parser.add_argument("--rounds", action="store_true", help="Cover every D1 vs A1 change in hop recall")
    args = parser.parse_args()
    jobs = prepare(args.extend, args.rounds)
    await run_jobs(jobs, OUT)


async def run_jobs(jobs, destination):
    answers = destination / "answers.jsonl"
    done = {r["key"]: r for r in map(json.loads, answers.read_text().splitlines())} if answers.exists() else {}
    assert done.keys() <= jobs.keys()
    queue = sorted(jobs.keys() - done.keys())
    random.Random(SEED).shuffle(queue)
    print("Unique prompts", len(jobs), "remaining", len(queue))
    gate = asyncio.Semaphore(4)
    start = time.monotonic()
    async with httpx.AsyncClient(timeout=240, trust_env=False) as client:
        models = (await client.get(URL + "/models")).raise_for_status().json()["data"]
        root = next(m["root"] for m in models if m["id"] == MODEL)
        assert root.endswith("ee0ef6023621cff504d758262d4e04895a5af4a2")
        (destination / "generation.json").write_text(json.dumps({"root": root, **OPTIONS}, indent=2))

        async def one(key):
            k, payload, sources, question = jobs[key]
            async with gate:
                resp = await client.post(URL + "/chat/completions", json=payload)
                result = resp.raise_for_status().json()
                choice = result["choices"][0]
                text = choice["message"].get("content") or ""
                rec = {"qid": k, "key": key, "finish": choice["finish_reason"], "usage": result["usage"],
                       "answer": fix_block_chapters(text, sources, question)}
                with answers.open("a") as f:
                    print(json.dumps(rec, ensure_ascii=False), file=f)
                done[key] = rec
                print(len(done), "of", len(jobs), "elapsed", round(time.monotonic()-start, 1), rec["finish"])

        results = await asyncio.gather(*(one(k) for k in queue), return_exceptions=True)
        errors = [r for r in results if isinstance(r, Exception)]
        if errors:
            raise errors[0]
    assert done.keys() == jobs.keys()
    assert all(r["answer"].strip() and r["finish"] == "stop" for r in done.values())


if __name__ == "__main__":
    asyncio.run(main())
