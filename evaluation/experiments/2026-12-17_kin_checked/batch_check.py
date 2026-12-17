"""Generate only changes, holding the two old baseline rounds fixed."""
import asyncio
import json

from anchors import MISS, OUT, SETS, data, digest, load, request
from evidence import inputs
from generate import OPTIONS, build_context, build_messages, run_jobs
from links import LinkedGraph
from resolve import Resolver


def prepare(solver):
    readings = {r["key"]: r["reading"] for r in load(OUT / "readings.jsonl")}
    jobs, records = {}, {}
    for name in SETS:
        for k, q, src, initial, old in data(name):
            baseline = old["cards"]["full"]
            retry = readings[digest(request(q, src))] if baseline["status"] in MISS else None
            card, reading = solver.attach(q, src, initial, retry)
            if not old["keys"]:
                assert card["full"] == baseline["full"], k
                continue

            def prompt(block):
                return dict(OPTIONS, messages=build_messages(q, build_context(src), block))

            before = old["keys"]["full"]
            assert digest(prompt(baseline["full"])) == before
            body = prompt(card["full"])
            key = digest(body)
            if key != before:
                jobs[key] = (k, body, src, q)
            records[k] = dict(dataset=name, question=q, reading=reading, card=card,
                              old_status=baseline["status"], base_key=before, key=key)
            print(k, q, card.get("kinds", card["status"]), "/".join(card.get("names", [])))
    return jobs, records


async def main():
    jobs, records = prepare(Resolver(LinkedGraph(*inputs())))
    path = OUT / "records.json"
    packed = json.dumps(records, ensure_ascii=False, sort_keys=True)
    if path.exists():
        assert path.read_text() == packed, "Use a new output directory for a changed method"
    else:
        path.write_text(packed)
    for i in (1, 2):
        folder = OUT / f"round{i}"
        folder.mkdir(exist_ok=True)
        if jobs:
            await run_jobs(jobs, folder)


if __name__ == "__main__":
    asyncio.run(main())
