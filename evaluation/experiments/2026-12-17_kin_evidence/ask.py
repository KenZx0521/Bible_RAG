"""Run one or more new questions through the local staging D1 and evidence card."""
import argparse
import asyncio
import json

import httpx

from collect import BUILD, embedder, graph, reranker, retrieve, settings, startup
from evidence import EvidenceGraph, inputs
from generate import OPTIONS, URL, build_context, build_messages
from reader import MODEL, payload, relevant
from run import Grounded
from utils.citations import fix_block_chapters


async def complete(client, request):
    response = await client.post(URL + "/chat/completions", json=request)
    choice = response.raise_for_status().json()["choices"][0]
    if choice["finish_reason"] == "length":
        return None
    if choice["finish_reason"] != "stop":
        raise RuntimeError(choice["finish_reason"])
    return choice["message"]["content"]


async def answer(client, solver, question, evidence_only):
    collected = await retrieve("query", question, True)
    ids = collected["arms"].get("D1", collected["arms"]["N"])["ids"]
    sources = [collected["sources"][i] for i in ids]
    query = None
    if relevant(question):
        text = await complete(client, payload(question, sources))
        if text:
            query = json.loads(text)
    card = solver.render(question, sources, query)
    record = dict(question=question, passages=ids, status=card["status"], ids=card.get("ids", []),
                  names=card.get("names", []), units=card.get("units", []), evidence=card["full"])
    if not evidence_only:
        messages = build_messages(question, build_context(sources), card["full"])
        text = await complete(client, dict(OPTIONS, messages=messages))
        if not text:
            raise RuntimeError("No complete answer")
        record["answer"] = fix_block_chapters(text, sources, question)
    return record


async def main(args):
    if settings.rag_env != "staging" or settings.rag_build_id != BUILD:
        raise ValueError(f"Set staging and {BUILD}")
    async with httpx.AsyncClient(timeout=240, trust_env=False) as client:
        models = (await client.get(URL + "/models")).raise_for_status().json()["data"]
        if not any(m["id"] == MODEL and m["root"].endswith("ee0ef6023621cff504d758262d4e04895a5af4a2")
                   for m in models):
            raise RuntimeError("Local Gemma revision mismatch")
        solver = Grounded(EvidenceGraph(*inputs()))
        embedder.init_model()
        reranker.init_reranker()
        fp = dict(bge_m3=embedder.get_fingerprint(), reranker=reranker.get_fingerprint())
        try:
            await startup.run(fp)
            if not (await graph.usable()).ready:
                raise RuntimeError("Graph unavailable")
            for question in args.questions:
                result = await answer(client, solver, question, args.evidence_only)
                print(json.dumps(result, ensure_ascii=False), flush=True)
        finally:
            await startup.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("questions", nargs="+")
    parser.add_argument("--evidence-only", action="store_true")
    asyncio.run(main(parser.parse_args()))
