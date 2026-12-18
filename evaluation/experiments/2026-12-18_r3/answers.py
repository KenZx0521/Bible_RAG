"""Rebuild both R3 prompts in staging and generate the differing pairs on localhost."""

import asyncio
import hashlib
import json
import os
import random
import time
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import httpx

import pairs
import verify
import collect
import generate  # frozen 2026-12-17 model and decoding configuration
from models.request import QueryRequest
from routers import query
from serving import context, graph, startup
from utils import generator
from utils.citations import fix_block_chapters
from utils.llm import get_llm_client

INPUT = pairs.OUT / "single"
OUT = Path(os.environ.get("R3_ANSWER_DIR", INPUT / "generation"))


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()


def dump(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n")


def rows():
    groups = verify.datasets()
    for group, questions in groups.items():
        data = list(map(json.loads, (INPUT / f"{group}.jsonl").read_text().splitlines()))
        assert len(data) == len(questions) and {r["qid"] for r in data} == questions.keys()
        for row in data:
            if row["route"] == "R3":
                yield group, questions[row["qid"]], row


async def prompt(question, strategies, expected):
    # Capture the final input after all the ordinary card and keyword decisions.
    record = {}

    async def capture(req, results, card, *, r3_evidence=False):
        assert not r3_evidence
        messages = generator.build_messages(req.question, generator.build_context(results), query._aux_block(card))
        record.update(payload={**generate.OPTIONS, "messages": messages}, sources=results,
                      question=req.question, evidence=query._evidence(card))
        return ""

    with patch.object(query, "_answer", capture):
        r = await query.rag_query(QueryRequest(question=question, top_k=5, graph_strategies=strategies,
                                              use_graph=True, use_keyword_slot=True, fusion_alpha=0.3,
                                              use_r3_evidence=False))
    stats = r.retrieval_stats
    assert stats.route_used == "R3" and not stats.strategy_errors, stats.strategy_errors
    assert not stats.graph_walk["skip_reason"]
    assert not stats.person_pair or not stats.person_pair["skip_reason"]
    assert [s.id for s in r.sources] == [s["id"] for s in expected]
    record.update(card=r.aux_card.kind if r.aux_card else None,
                  read=(stats.kin_card or {}).get("read_by"), reason=(stats.kin_card or {}).get("skip_reason"))
    return record


async def prepare():
    meta = json.loads((verify.BASE / "run.json").read_text())
    cfg = collect.settings
    assert cfg.rag_env == "staging" and cfg.rag_build_id == meta["build"]
    assert cfg.llm_provider == "vllm" and cfg.vllm_base_url + "/v1" == generate.URL
    assert cfg.vllm_model == generate.MODEL and cfg.rag_regnal_card and cfg.rag_gen_card
    assert all(getattr(cfg, k) == v for k, v in meta["config"].items())
    items = list(rows())
    assert len(items) == 169
    collect.embedder.init_model()
    collect.reranker.init_reranker()
    fp = dict(bge_m3=collect.embedder.get_fingerprint(), reranker=collect.reranker.get_fingerprint())
    assert fp == meta["encoders"]
    reads, audit, jobs = {}, {}, {}
    client = get_llm_client()
    original = client.chat_json

    async def cached(*args, **kwargs):
        key = digest([args, kwargs])
        if key not in reads:
            reads[key] = await original(*args, **kwargs)
        return reads[key]

    try:
        await startup.run(fp)
        old = context.active()
        assert old.build.build_id == meta["build"] and (await graph.usable()).ready
        context.install(pairs.candidate(old), context.handshake())
        with patch.object(client, "chat_json", cached):
            for i, (group, question, row) in enumerate(items, 1):
                qid = row["qid"]
                assert qid not in audit
                inputs = {}
                audit[qid] = {"group": group}
                for arm, strategies in (("before", pairs.DEFAULT), ("after", pairs.TRIAL)):
                    rec = await prompt(question, strategies, row[arm])
                    key = digest(rec["payload"])
                    audit[qid][arm] = dict(key=key, card=rec["card"], read=rec["read"], reason=rec["reason"],
                                           evidence=rec["evidence"])
                    inputs[key] = dict(qid=qid, **rec)
                assert inputs.keys() == {audit[qid][arm]["key"] for arm in ("before", "after")}
                if len(inputs) == 2:
                    jobs.update(inputs)
                else:
                    assert audit[qid]["before"]["evidence"] == audit[qid]["after"]["evidence"]
                if i % 25 == 0 or i == len(items):
                    print(i, "R3 pairs checked,", len(jobs), "prompts,", len(reads), "auxiliary calls")
    finally:
        await startup.stop()
    dump(OUT / "audit.json", audit)
    dump(OUT / "prompts.json", jobs)
    return jobs


async def run(jobs, *, out=OUT, numbered_blocks=True):
    path = out / "answers.jsonl"
    records = list(map(json.loads, path.read_text().splitlines())) if path.exists() else []
    done = {r["key"]: r for r in records}
    assert len(records) == len(done) and done.keys() <= jobs.keys()
    queue = sorted(jobs.keys() - done.keys())
    random.Random(generate.SEED).shuffle(queue)
    gate = asyncio.Semaphore(4)
    start = time.monotonic()
    async with httpx.AsyncClient(timeout=240, trust_env=False) as client:
        models = (await client.get(generate.URL + "/models")).raise_for_status().json()["data"]
        model = next(m for m in models if m["id"] == generate.MODEL)
        assert model["root"].endswith("ee0ef6023621cff504d758262d4e04895a5af4a2")
        dump(out / "model.json", dict(root=model["root"], **generate.OPTIONS))

        async def one(key):
            job = jobs[key]
            assert digest(job["payload"]) == key
            async with gate:
                resp = await client.post(generate.URL + "/chat/completions", json=job["payload"])
                data = resp.raise_for_status().json()
                choice = data["choices"][0]
                text = choice["message"].get("content") or ""
                assert choice["finish_reason"] == "stop" and text.strip(), (key, choice["finish_reason"])
                answer = (fix_block_chapters(text, job["sources"], job["question"], job["evidence"])
                          if numbered_blocks else text)
                rec = dict(qid=job["qid"], key=key, answer=answer, usage=data["usage"], finish="stop")
                with path.open("a") as stream:
                    print(json.dumps(rec, ensure_ascii=False), file=stream)
                done[key] = rec
                print(len(done), "/", len(jobs), "completed in", round(time.monotonic()-start, 1), "s")

        results = await asyncio.gather(*(one(k) for k in queue), return_exceptions=True)
        for result in results:
            if isinstance(result, Exception):
                raise result
    assert done.keys() == jobs.keys()
    print("Completed", len(done), "answers. Cards", Counter(job["card"] for job in jobs.values()))


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "prompts.json"
    if path.exists():
        assert (OUT / "audit.json").exists()
        prompts = json.loads(path.read_text())
        for key, job in prompts.items():
            assert digest(job["payload"]) == key
            assert {k: v for k, v in job["payload"].items() if k != "messages"} == generate.OPTIONS
    else:
        assert not (OUT / "answers.jsonl").exists()
        prompts = await prepare()
    await run(prompts)


if __name__ == "__main__":
    asyncio.run(main())
