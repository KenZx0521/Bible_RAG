"""Lock methods, then select transfer probes by surface form alone and run the actual D1 pipeline."""
import asyncio
import hashlib
import json
import re
import sys

from ask_events import question, session
from batch import HERE, OUT, load, previous_freeze, save
from episodes import Episodes
from evidence import inputs

FILES = ("design.md", "episodes.py", "event_query.py", "ask_events.py", "batch.py", "probe.py")


def freeze():
    return {**previous_freeze(), **{f"{HERE.name}/{n}": hashlib.sha256((HERE / n).read_bytes()).hexdigest()
                                   for n in FILES}}


def sample(corpus):
    # No graph, known scores, or choice of favourable model answers.
    for v in corpus.verses:
        if not v.tokens or "生了" not in v.text or "名叫" not in v.text:
            continue
        prefix = re.split("生了(?:一個)?兒子，", v.text)
        if len(prefix) != 2 or not re.match("(?:給他)?(?:起)?名叫", prefix[1]):
            continue
        subject = [x for x in v.tokens if x.end <= len(prefix[0])]
        if not subject:
            continue
        parent = subject[-1]
        if prefix[0][parent.end:] not in ("", "也", "就懷孕。日期滿足，", "，與她同寢，她就", "又與妻子同房，她就"):
            continue
        hint = v.text[:v.text.index("兒子，") + 2]
        q = f"經文寫道「{hint}」，{parent.norm_key}是這個孩子的甚麼人？"
        yield dict(unit=v.unit_key, question=q, parent=parent.norm_key, passage=v.text)


async def run():
    save("freeze.json", freeze())
    c, rulers = inputs()
    cases = list(sample(c))
    save("probes.json", cases)
    print(len(cases), "probes")
    if "collect" not in sys.argv:
        for r in cases:
            print(r["unit"], r["question"])
        return
    cached = OUT / "probes.jsonl"
    done = {r["question"] for r in load(cached)} if cached.exists() else set()
    async with session() as runtime:
        index = Episodes(runtime[-1].g, rulers)
        for r in cases:
            if r["question"] in done:
                continue
            response = await question(*runtime, index, r["question"], compare=True)
            with cached.open("a") as f:
                print(json.dumps(response, ensure_ascii=False), file=f)
            print(r["unit"], response["method"], response["answer"][-70:])


if __name__ == "__main__":
    asyncio.run(run())
