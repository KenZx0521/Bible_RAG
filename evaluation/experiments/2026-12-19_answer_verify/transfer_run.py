"""Post-hoc targeted panel. The frozen driver still performs both full queries."""
import asyncio
import json
from pathlib import Path
import sys

import verify_run as driver

engine = driver.engine
HERE = driver.HERE
LOCK = HERE / "transfer_lock.json"


def fingerprint():
    assert driver.fingerprint() == driver.read(HERE / "freeze.json")
    sha = engine.collect.sha
    return dict(primary=sha(HERE / "freeze.json"), panel=sha(HERE / "transfer.md"),
                plan=sha(HERE / "transfer_plan.md"), driver=sha(Path(__file__)))


def questions(part):
    assert part == "transfer" and driver.read(LOCK) == fingerprint()
    data = (HERE / "transfer.md").read_text().split(chr(96)*3+"json")[1].split(chr(96)*3)[0]
    rows = json.loads(data)
    assert {x["qid"] for x in rows} == {f"D{n:02d}" for n in range(1,13)} and len(rows) == 12
    assert len({x["group"] for x in rows}) == 6
    for group in {x["group"] for x in rows}:
        assert {x["eligible"] for x in rows if x["group"]==group} == {"count", "multi"}
    previous = set(driver.questions("dev").values()) | set(driver.questions("holdout").values())
    assert not any(x["question"] in previous for x in rows)
    return {r["qid"]: r["question"] for r in rows}


if __name__ == "__main__":
    if sys.argv[1] == "freeze":
        driver.save(LOCK, fingerprint())
    else:
        assert sys.argv[1] == "transfer"
        engine.questions, engine.run = questions, driver.matched
        engine.OUT, engine.HERE = driver.OUT, HERE
        asyncio.run(engine.main("transfer", ["base", "candidate"]))
