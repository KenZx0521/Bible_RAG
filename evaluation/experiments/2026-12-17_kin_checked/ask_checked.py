"""Use the staging retriever with the checked in-memory graph, without writing to services."""
import argparse
import asyncio
from contextlib import asynccontextmanager
import json

import httpx

from anchors import MISS, read_again, request
from ask import complete
from collect import BUILD, embedder, graph, reranker, retrieve, settings, startup
from evidence import EvidenceGraph, inputs
from generate import MODEL, OPTIONS, URL, build_context, build_messages
from links import LinkedGraph
from reader import payload, relevant
from resolve import Resolver
from run import Grounded
from utils.citations import fix_block_chapters
from verified import verify


@asynccontextmanager
async def session():
    if settings.rag_env != "staging" or settings.rag_build_id != BUILD:
        raise ValueError(f"Set staging and {BUILD}")
    async with httpx.AsyncClient(timeout=240, trust_env=False) as client:
        models = (await client.get(URL + "/models")).raise_for_status().json()["data"]
        if not any(m["id"] == MODEL and m["root"].endswith("ee0ef6023621cff504d758262d4e04895a5af4a2")
                   for m in models):
            raise RuntimeError("Local Gemma revision mismatch")
        corpus, rulers = inputs()
        original = Grounded(EvidenceGraph(corpus, rulers))
        solver = Resolver(LinkedGraph(corpus, rulers))
        embedder.init_model()
        reranker.init_reranker()
        try:
            await startup.run(dict(bge_m3=embedder.get_fingerprint(), reranker=reranker.get_fingerprint()))
            if not (await graph.usable()).ready:
                raise RuntimeError("Graph unavailable")
            yield client, original, solver
        finally:
            await startup.stop()


async def generate(client, q, src, block):
    body = dict(OPTIONS, messages=build_messages(q, build_context(src), block))
    raw = await complete(client, body)
    if not raw:
        raise RuntimeError("No complete answer")
    return fix_block_chapters(raw, src, q)


async def answer(client, original, solver, q, evidence_only=False, compare=False):
    row = await retrieve("query", q, True)
    ids = row["arms"].get("D1", row["arms"]["N"])["ids"]
    src = [row["sources"][i] for i in ids]
    query = extra = None
    if relevant(q):
        raw = await complete(client, payload(q, src))
        query = json.loads(raw) if raw else None
    baseline = original.render(q, src, query)
    if baseline["status"] in MISS:
        extra = (await read_again(client, request(q, src)))["reading"]
    card, used = solver.attach(q, src, query, extra)
    check = verify(solver, q, src, used, card)
    record = dict(question=q, passages=ids, names=card.get("names", []),
                  status=card["status"], retried=extra is not None,
                  evidence=card["full"], reason=check["reason"], fields=check.get("fields", {}),
                  units=check.get("units", card.get("units", [])))
    if not evidence_only:
        if compare:
            record["baseline"] = await generate(client, q, src, baseline["full"])
        if check["answer"]:
            record.update(method="checked", answer=check["answer"])
        elif compare and baseline["full"] == card["full"]:
            record.update(method="generated", answer=record["baseline"])
        else:
            record.update(method="generated", answer=await generate(client, q, src, card["full"]))
    return record


async def main(args):
    async with session() as runtime:
        for q in args.questions:
            result = await answer(*runtime, q, args.evidence_only)
            print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("questions", nargs="+")
    parser.add_argument("--evidence-only", action="store_true")
    asyncio.run(main(parser.parse_args()))
