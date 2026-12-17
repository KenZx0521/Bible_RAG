"""Repeat plain and full in one batch after seeing the single-question discrepancy."""
import asyncio
import json

from generate import OPTIONS, build_context, build_messages, run_jobs
from reader import contexts, digest, load, read_questions
from run import OUT, manifest


def requests():
    assert manifest() == json.loads((OUT / "freeze.json").read_text())
    jobs = {}
    for dataset in ("v3", "fresh", "challenge"):
        details = json.loads((OUT / dataset / "details.json").read_text())
        if dataset == "challenge":
            folder = OUT / "challenge_input"
            questions = json.loads((folder / "fresh_questions.json").read_text())
            sources = {}
            for r in load(folder / "fresh.jsonl"):
                ids = r["arms"].get("D1", r["arms"]["N"])["ids"]
                sources[r["qid"]] = [r["sources"][i] for i in ids]
        else:
            questions, sources = read_questions(dataset), contexts(dataset)
        for k, entry in details.items():
            if not entry["keys"]:
                continue
            q, src = questions[k], sources[k]
            for arm in ("plain", "full"):
                block = "" if arm == "plain" else entry["cards"]["full"]["full"]
                messages = build_messages(q, build_context(src), block)
                body = dict(OPTIONS, messages=messages)
                key = digest(body)
                assert key == entry["keys"][arm]
                jobs[key] = (k, body, src, q)
    return jobs


if __name__ == "__main__":
    folder = OUT / "repeat"
    folder.mkdir(exist_ok=True)
    asyncio.run(run_jobs(requests(), folder))
