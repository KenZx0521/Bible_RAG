"""Post-hoc royal-family stress test. Independent of the W sample and excluded from its score."""
import asyncio
import json
from pathlib import Path
import replay_backend as replay

engine = replay.engine
source = replay.HERE / "royal_probe.md"


def questions(part):
    assert replay.read(replay.HERE / "freeze.json") == replay.fingerprint()
    s = source.read_text()
    data = json.loads(s.split(chr(96)*3 + "json")[1].split(chr(96)*3)[0])
    assert len(set(x["qid"] for x in data)) == len(data)
    return {r["qid"]:r["question"] for r in data}


if __name__ == "__main__":
    replay.save(replay.HERE/"probe_lock.json", dict(q=engine.collect.sha(source),
                code=engine.collect.sha(replay.HERE/"freeze.json"), runner=engine.collect.sha(Path(__file__))))
    engine.questions, engine.run = questions, replay.paired
    engine.OUT, engine.HERE = replay.OUT, replay.HERE
    asyncio.run(engine.main("probe", ["base", "candidate"]))
