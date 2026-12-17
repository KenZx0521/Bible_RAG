"""Post-hoc arm. Show role identification and elementary steps, without the final kin term.

The direct edge in a one-step question would itself be the answer. In this case
keep the identification only. Children's birth order and the two sons' names
can still be inferred from that text. Use the same quotes as the original arms.
"""
import asyncio
import json

from batch import OUT, build_context, build_messages, digest, replay, run_jobs, save
from episodes import Episodes
from event_query import RELATION
from evidence import inputs
from links import LinkedGraph
from probe import freeze


def steps(records, original):
    c, rulers = inputs()
    index = Episodes(LinkedGraph(c, rulers), rulers)
    jobs, mapping = {}, {}
    for k, r in records.items():
        event = r["event"]
        if not event:
            continue
        _, before, src, q = original[r["prompts"]["quotes"]]
        match, = [x for x in index.items if x.actor == event["actor"] and list(x.scene) == event["scene"]]
        # For an unnamed mother keep only the explicit family membership.
        facts = [match.identification.split("。")[0] + "。" if event["kind"] == "mother"
                 else match.identification]
        if len(event["path"]) > 1:
            for e in event["path"]:
                facts.append(f'{index.name(e["dst"])}是{index.name(e["src"])}的{RELATION[e["role"]]}。')
        assert RELATION[event["code"]] not in "".join(facts)
        block = event["quotes"] + "\n事件角色與逐步關係\n" + "\n".join(facts)
        body = dict(before, messages=build_messages(q, build_context(src), block))
        key = digest(body)
        mapping[k] = dict(key=key, facts=facts)
        jobs[key] = (k, body, src, q)
    return jobs, mapping


async def main():
    assert freeze() == json.loads((OUT / "freeze.json").read_text())
    records, original, _ = replay()
    save("records.json", records)
    jobs, mapping = steps(records, original)
    save("steps.json", mapping)
    for i in (1, 2):
        folder = OUT / f"steps{i}"
        folder.mkdir(exist_ok=True)
        await run_jobs(jobs, folder)


if __name__ == "__main__":
    asyncio.run(main())
