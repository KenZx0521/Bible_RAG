"""Additional arms under the same frozen reader. Reuse only exact requests from the main run."""
import asyncio
import random
import sys

from blind import packet, read, lines
from run_revision import ARCHIVE, HERE, OUT, Session, answer, pipeline, existing, freeze


async def run(name):
    pilot = name == "pilot"
    assert pilot or name == "components"
    main = OUT / ("pilot" if pilot else "v3")
    directory = OUT / name
    questions = {r["qid"]:r["question"] for r in read(HERE / "pilot.json")} if pilot else existing()
    src = {r["qid"]:r for r in lines(directory / "sources.jsonl")}
    assert set(src) == set(questions)
    history = {} if pilot else {r["qid"]:r for r in lines(ARCHIVE / "v3.jsonl")}
    if not pilot:
        arms_needed = ('D0','D1','Z0','Z1','core','bm25')
        for k, r in src.items():
            assert set(arms_needed) <= r['arms'].keys()
            # The common reader also expects the no-walk arm for routes without expansion.
            r['arms']['N'] = history[k]['arms']['N']
            for arm in ("D0","D1"):
                if r["arms"][arm]["ids"] != history[k]["arms"][arm]["ids"]:
                    print(k, arm, "different")
    arms = ("N","L0") if pilot else ("D0","D1","Z0","Z1","core","bm25")
    prior = read(main / "answers.json")
    base = {row["key"]:row for row in lines(main / "calls.jsonl")}
    runtime = pipeline()
    async with Session(directory / "extra") as session:
        assert not session.cache.keys() & base.keys()
        session.cache.update(base)
        if not pilot:
            session.limiter = asyncio.Semaphore(28)
        todo = [(k,a) for k in sorted(src) for a in arms]
        random.Random(20261219).shuffle(todo)
        result = await asyncio.gather(*(answer(session, runtime, k, a, questions[k], src[k]) for k,a in todo))
        if pilot:
            result.extend(prior)
        else:
            main_d = {r["qid"]:r for r in prior if r["arm"]=="D1"}
            for row in result:
                if row["arm"] == "D1" and row["sources"] == main_d[row["qid"]]["sources"]:
                    assert row["answer_sha"] == main_d[row["qid"]]["answer_sha"]
        freeze(directory / "extended.json", result)
        print(name, "distinct calls added", len(session.cache)-len(base))
        packet(name, result, {"read":1904})


if __name__ == "__main__":
    asyncio.run(run(sys.argv[1]))
