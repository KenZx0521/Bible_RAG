"""Single-question research entry point. Reads staging and holds role IDs in memory only."""
import argparse
import asyncio
import json

from ask_checked import MISS, complete, generate, payload, read_again, relevant, request, retrieve, session, verify
from episodes import Episodes
from event_query import resolve_event
from evidence import inputs


async def question(client, original, solver, index, q, evidence_only=False, compare=False):
    raw = await retrieve("query", q, True)
    ids = raw["arms"].get("D1", raw["arms"]["N"])["ids"]
    src = [raw["sources"][i] for i in ids]
    reading = extra = None
    if relevant(q):
        text = await complete(client, payload(q, src))
        reading = json.loads(text) if text else None
    if original.render(q, src, reading)["status"] in MISS:
        extra = (await read_again(client, request(q, src)))["reading"]
    card, used = solver.attach(q, src, reading, extra)
    previous = verify(solver, q, src, used, card)
    result = dict(question=q, passages=ids, prior_status=card["status"])
    event = resolve_event(index, solver, q, src, card)
    if event:
        result.update(method="event", **event)
        if compare and not evidence_only:
            result["baseline"] = previous["answer"] or await generate(client, q, src, card["full"])
    else:
        result.update(method="checked" if previous["answer"] else "generated", reason=previous["reason"],
                      units=previous.get("units", card.get("units", [])), full=card["full"])
        if not evidence_only:
            result["answer"] = previous["answer"] or await generate(client, q, src, card["full"])
            if compare:
                result["baseline"] = result["answer"]
    if evidence_only:
        result.pop("answer", None)
    return result


async def main(args):
    async with session() as runtime:
        index = Episodes(runtime[-1].g, inputs()[1])
        for q in args.questions:
            result = await question(*runtime, index, q, evidence_only=args.evidence_only)
            print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("questions", nargs="+")
    parser.add_argument("--evidence-only", action="store_true")
    asyncio.run(main(parser.parse_args()))
