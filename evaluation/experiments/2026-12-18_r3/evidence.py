"""Replay exactly the 38 saved requests with R3 evidence formatting, keeping both retrieval arms."""

import argparse
import asyncio
import csv
import json

import answers
from utils import generator

BASE = answers.OUT
TRIAL = BASE / "evidence"


def prepare():
    original = json.loads((BASE / "prompts.json").read_text())
    assert len(original) == 38
    jobs, mapping = {}, {}
    for key, job in original.items():
        payload = job["payload"]
        assert answers.digest(payload) == key
        assert {k: v for k, v in payload.items() if k != "messages"} == answers.generate.OPTIONS
        question, sources = job["question"], job["sources"]
        assert job["card"] in (None, "kin")
        aux = None
        if job["card"]:
            user = payload["messages"][1]["content"]
            aux = user.split(generator.AUX_LABEL + "\n", 1)[1].split("\n\n---\n", 1)[0]
        assert generator.build_messages(question, generator.build_context(sources), aux) == payload["messages"]
        context = generator.build_context(sources, r3_evidence=True)
        new = dict(payload, messages=generator.build_messages(question, context, aux, r3_evidence=True))
        mapping[key] = new_key = answers.digest(new)
        jobs[new_key] = dict(job, payload=new)
    assert len(jobs) == len(mapping) and not jobs.keys() & original.keys()
    return jobs, mapping


async def repeat_gains(jobs, mapping):
    """Descriptive stability check on the initial gains. Keep these out of the original scores."""
    with (TRIAL / "paired.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    gains = [r for r in rows if int(r["evidence"]) > int(r["original"])]
    original = json.loads((BASE / "prompts.json").read_text())
    lookup = {k[:12]: k for k in original}
    assert len(lookup) == len(original) == len(rows)
    selected = [lookup[r["original_key"]] for r in gains]
    assert all(mapping[k].startswith(r["evidence_key"]) and jobs[mapping[k]]["qid"] == r["qid"]
               for k, r in zip(selected, gains))
    for n in (1, 2):
        for name, subset in (("original", {k: original[k] for k in selected}),
                             ("evidence", {mapping[k]: jobs[mapping[k]] for k in selected})):
            out = TRIAL / f"repeat_{n}" / name
            out.mkdir(parents=True, exist_ok=True)
            await answers.run(subset, out=out, numbered_blocks=name == "original")
            assert (out / "model.json").read_bytes() == (BASE / "model.json").read_bytes()


async def main(repeat):
    jobs, mapping = prepare()
    TRIAL.mkdir(exist_ok=True)
    for filename, value in (("keys.json", mapping), ("prompts.json", jobs)):
        path = TRIAL / filename
        if path.exists():
            assert json.loads(path.read_text()) == value, "use a separate directory for a different prompt"
        else:
            answers.dump(path, value)
    await answers.run(jobs, out=TRIAL, numbered_blocks=False)
    assert (BASE / "model.json").read_bytes() == (TRIAL / "model.json").read_bytes()
    if repeat:
        await repeat_gains(jobs, mapping)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat-gains", action="store_true", help="run after scoring the initial pairs")
    asyncio.run(main(parser.parse_args().repeat_gains))
