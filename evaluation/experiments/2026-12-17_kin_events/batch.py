"""Replay the prior inputs, compose event arms and run paired changes only."""
import asyncio
import json
import os
from pathlib import Path
import sys

from anchors import MISS, OUT as OLD, SETS, data, digest, load, request
from episodes import Episodes
from event_query import resolve_event
from evidence import inputs
from generate import OPTIONS, build_context, build_messages, run_jobs
from links import LinkedGraph
from resolve import Resolver
from transfer import freeze as previous_freeze

HERE = Path(__file__).resolve().parent
BASE = HERE.parent / "2026-12-17_kin_checked"
OUT = Path(os.getenv("KIN_EVENTS_DIR", "evaluation/results_kin_events_20261217_r2"))


def save(name, obj):
    path = OUT / name
    packed = json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2)
    if path.exists():
        if path.read_text() != packed:
            raise ValueError(f"{name} changed. Use another KIN_EVENTS_DIR.")
    else:
        path.write_text(packed)


def replay():
    assert previous_freeze() == json.loads((BASE / "freeze.json").read_text())
    c, rulers = inputs()
    solver = Resolver(LinkedGraph(c, rulers))
    index = Episodes(solver.g, rulers)
    prior = json.loads((OLD / "records.json").read_text())
    direct = json.loads((OLD / "checked.json").read_text())
    retry = {r["key"]: r for r in load(OLD / "readings.jsonl")}
    records, jobs, other = {}, {}, {}
    for dataset in SETS:
        for k, q, src, first, baseline in data(dataset):
            extra = None
            if baseline["cards"]["full"]["status"] in MISS:
                extra = retry[digest(request(q, src))]["reading"]
            card, _ = solver.attach(q, src, first, extra)
            resolved = resolve_event(index, solver, q, src, card)
            if k not in prior:
                assert card["full"] == baseline["cards"]["full"]["full"]
                other[k] = resolved and resolved["kind"]
                continue

            def body(block):
                return dict(OPTIONS, messages=build_messages(q, build_context(src), block))

            assert digest(body(card["full"])) == prior[k]["key"]
            assert q == prior[k]["question"] and card["status"] == prior[k]["card"]["status"]
            records[k] = dict(prior_status=card["status"], prior_key=prior[k]["key"],
                              dataset=dataset, event=resolved, prompts={})
            if resolved:
                assert not direct[k]["answer"] and not card["full"]
                print(k, resolved["answer"], flush=True)
                for arm in ("quotes", "full"):
                    payload = body(resolved[arm])
                    key = digest(payload)
                    jobs[key] = (k, payload, src, q)
                    records[k]["prompts"][arm] = key
    assert len(other) == 119 and not any(other.values()), other
    assert records.keys() == prior.keys()
    return records, jobs, other


async def main():
    OUT.mkdir(parents=True, exist_ok=True)
    records, jobs, other = replay()
    save("records.json", records)
    save("other.json", other)
    print("Changed", len(jobs)//2, "of", len(records), "other", len(other))
    if "generate" in sys.argv:
        for i in (1, 2):
            folder = OUT / f"round{i}"
            folder.mkdir(exist_ok=True)
            await run_jobs(jobs, folder)


if __name__ == "__main__":
    asyncio.run(main())
