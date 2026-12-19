"""Focused, post-hoc stress test. Leave the model and the independent S run frozen."""
import asyncio
import json
from pathlib import Path
import replay

engine, here = replay.engine, replay.HERE


def questions(part):
    assert replay.read(here/"freeze.json") == replay.fingerprint()
    s = (here/"transfer.md").read_text()
    rows = json.loads(s.split(chr(96)*3+"json")[1].split(chr(96)*3)[0])
    assert len({r["qid"] for r in rows})==len(rows)
    return {r["qid"]:r["question"] for r in rows}


if __name__=="__main__":
    replay.save(here/"transfer_lock.json",dict(questions=engine.collect.sha(here/"transfer.md"),
                freeze=engine.collect.sha(here/"freeze.json"), runner=engine.collect.sha(Path(__file__))))
    engine.questions, engine.run, engine.OUT, engine.HERE = questions, replay.paired, replay.OUT, here
    asyncio.run(engine.main("transfer", ["base","candidate"]))
