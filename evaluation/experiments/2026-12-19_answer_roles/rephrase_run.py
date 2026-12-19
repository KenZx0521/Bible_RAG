"""Run a separate diagnostic on the seven changed development questions."""
import asyncio
import hashlib
import json
import sys

from roles_run import HERE, OUT, engine, fingerprint, matched, read, save


def lock():
    assert read(HERE / "freeze.json") == fingerprint()
    return {f: hashlib.sha256((HERE / f).read_bytes()).hexdigest()
            for f in ("freeze.json", "rephrase_plan.md", "rephrase.md", "rephrase_run.py", "variants.py")}


if __name__ == "__main__":
    assert sys.argv[1] in ("freeze", "run")
    if sys.argv[1] == "freeze":
        save(HERE / "rephrase_lock.json", lock())
    else:
        assert lock() == read(HERE / "rephrase_lock.json")
        from variants import items
        questions = {k: v["question"] for k, v in items().items()}
        assert len(set(questions.values())) == len(questions) == 14
        engine.questions = lambda _: questions
        engine.run, engine.OUT, engine.HERE = matched, OUT, HERE
        asyncio.run(engine.main("rephrase", ["base", "candidate"]))
