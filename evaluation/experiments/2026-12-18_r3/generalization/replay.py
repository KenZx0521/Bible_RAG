"""Run each frozen question through rag_query with local, paired decoding."""
import asyncio
from contextvars import ContextVar
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from unittest.mock import patch

import httpx

import sample

sys.path.insert(0, str(sample.HERE.parent))
import pairs
import verify
import collect
import generate
from models.request import QueryRequest
from routers.query import rag_query
from serving import context, graph, startup
from utils.kg import kin_calc
from utils.llm import get_llm_client

OUT = Path(os.getenv("R3_GENERAL_DIR", "evaluation/results_r3_pairs_20261218/generalization"))
ARM = ContextVar("arm")
CALCULATE = kin_calc.calculate


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


async def conditional(*args):
    if ARM.get() != "D":
        return await CALCULATE(*args)


def cached(fn):
    tasks = {}

    async def once(*args, **kwargs):
        key = digest([args, kwargs])
        if key not in tasks:
            tasks[key] = asyncio.create_task(fn(*args, **kwargs))
        return await tasks[key]

    return once


async def ask(qid, question, arm):
    ARM.set(arm)
    trial = arm == "C"
    req = QueryRequest(question=question, top_k=5, use_graph=True, use_keyword_slot=True, fusion_alpha=0.3,
                       graph_strategies=pairs.TRIAL if trial else pairs.DEFAULT,
                       include_context=True, use_r3_evidence=arm != "A")
    r = await rag_query(req)
    s, card = r.retrieval_stats, r.aux_card
    calc = s.kin_calculation or {}
    assert not s.strategy_errors and r.sources and r.answer and "生成回答時發生錯誤" not in r.answer, (qid, arm)
    assert all(op.skip_reason not in ("error", "timeout", "unavailable", "read_error", "read_timeout")
               for op in r.graph_trace), (qid, arm, r.graph_trace)
    assert calc.get("skip_reason") in (None, "unverified"), (qid, arm, calc)
    if calc.get("text"):
        assert card.seed_source == "calculated" and card.text == calc["text"]
        *facts, end = [line for line in r.answer.splitlines() if line.strip()]
        expected = card.text.splitlines()
        assert sorted(facts) == sorted(expected[:-1]) and end == expected[-1]
    return dict(qid=qid, arm=arm, route=s.route_used, evidence=s.r3_evidence_used,
                calc="computed" if calc.get("text") else calc.get("skip_reason", "-"),
                used_pair=bool(s.person_pair), ids=[src.id for src in r.sources],
                context=[src.context for src in r.sources], answer=r.answer,
                card=card.model_dump() if card else None,
                trace=[op.model_dump(exclude_none=True) for op in r.graph_trace])


async def run(http, questions):
    async def generate_fixed(messages, **_):
        res = await http.post(generate.URL + "/chat/completions", json={**generate.OPTIONS, "messages": messages})
        reply = res.raise_for_status().json()["choices"][0]
        assert reply["finish_reason"] == "stop" and reply["message"]["content"]
        return reply["message"]["content"]

    gate = asyncio.Semaphore(5)
    started = time.monotonic()
    done = 0

    async def one(qid, question):
        nonlocal done
        async with gate:
            dst = OUT / f"{qid}.json"
            if not dst.exists():
                rows = {a: await ask(qid, question, a) for a in "ABC"}
                assert rows["A"]["ids"] == rows["B"]["ids"]
                assert len({r["route"] for r in rows.values()}) == 1
                if rows["B"]["calc"] == "computed":
                    rows["D"] = await ask(qid, question, "D")
                    assert rows["D"]["ids"] == rows["B"]["ids"] and rows["D"]["calc"] == "-"
                sample.freeze(dst, rows)
            done += 1
            if done % 5 == 0 or done == len(questions):
                print("Finished", done, "/", len(questions), "elapsed", round(time.monotonic()-started))

    client = get_llm_client()
    with patch.object(client, "chat", cached(generate_fixed)), patch.object(client, "chat_json", cached(client.chat_json)), \
            patch.object(kin_calc, "calculate", conditional):
        await asyncio.gather(*(one(k, q) for k, q in questions.items()))


async def main():
    frozen = json.loads((sample.HERE / "freeze.json").read_text())
    assert frozen == sample.manifest()
    questions = json.loads((sample.HERE / "questions.json").read_text())
    meta = json.loads((verify.BASE / "run.json").read_text())
    cfg = collect.settings
    assert cfg.rag_env == "staging" and cfg.rag_build_id == meta["build"]
    assert cfg.llm_provider == "vllm" and cfg.vllm_base_url + "/v1" == generate.URL and cfg.vllm_model == generate.MODEL
    assert cfg.rag_gen_card and cfg.rag_regnal_card and all(getattr(cfg, k) == v for k, v in meta["config"].items())
    async with httpx.AsyncClient(timeout=180, trust_env=False) as http:
        models = (await http.get(generate.URL + "/models")).raise_for_status().json()["data"]
        model = next(m["root"] for m in models if m["id"] == cfg.vllm_model)
        assert model.endswith("ee0ef6023621cff504d758262d4e04895a5af4a2")
        collect.embedder.init_model()
        collect.reranker.init_reranker()
        fp = dict(bge_m3=collect.embedder.get_fingerprint(), reranker=collect.reranker.get_fingerprint())
        assert fp == meta["encoders"]
        try:
            await startup.run(fp)
            active = pairs.candidate(context.active())
            context.install(active, context.handshake())
            assert active.build.build_id == meta["build"] and (await graph.usable()).ready
            OUT.mkdir(parents=True, exist_ok=True)
            lex = pairs.ROOT / "layers/route/route@d785434cacc3/routing_lexicon.json"
            sample.freeze(OUT / "run.json", dict(frozen=frozen, runner=sample.sha(Path(__file__)), model=model,
                          options=generate.OPTIONS, build=meta["build"], lexicon=sample.sha(lex)))
            await run(http, questions)
        finally:
            await startup.stop()


if __name__ == "__main__":
    asyncio.run(main())
