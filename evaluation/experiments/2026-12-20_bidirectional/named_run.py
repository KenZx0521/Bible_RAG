"""Secondary diagnostic on explicitly named pairs, with no changes to the primary run."""
import asyncio
import json
from pathlib import Path
import sys

from run_inverse import HERE, OUT, engine, fingerprint, read, save, matched, questions


def manifest():
    assert fingerprint()==read(HERE/"freeze.json")
    return {name: engine.collect.sha(HERE/name) for name in
            ("freeze.json","named_plan.md","named_run.py","named.md")}


def panel(part):
    assert part=="holdout"
    rows=json.loads((HERE/"named.md").read_text().split(chr(96)*3+"json")[1].split(chr(96)*3)[0])
    prior=questions("dev") | questions("holdout")
    assert len({r["group"] for r in rows})==12
    for group in {r["group"] for r in rows}:
        assert sorted(r["eligible"] for r in rows if r["group"]==group)==["forward","reverse"]
    result={r["qid"]:r["question"] for r in rows}
    assert set(result)=={f"IX{i:02d}" for i in range(1,25)}
    assert not (set(result) & prior.keys())
    assert len(rows)==len(set(result.values())-set(prior.values()))==24
    return result


if __name__=="__main__":
    lock = HERE/"named_lock.json"
    if sys.argv[1]=="freeze":
        panel("holdout")
        save(lock,manifest())
    else:
        assert sys.argv[1]=="run" and manifest()==read(lock)
        engine.questions,engine.run,engine.OUT,engine.HERE=panel,matched,OUT,HERE
        asyncio.run(engine.main("holdout",["base","candidate"]))
