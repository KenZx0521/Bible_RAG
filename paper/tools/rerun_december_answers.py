"""Run the December answer policy without prior retrieval, reading or answer caches.

From the repository root, source evaluation/experiments/2026-12-17_kin_events/local.sh
and use backend/.venv/bin/python. Only the main policy is run. Grade new outputs
separately. The six birth probes run once.
"""

import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

from ask_events import Episodes, generate, inputs, question, retrieve, session
from generate import OPTIONS, URL, build_context, build_messages
from reader import V3, digest

RUNS = Path("evaluation/experiments")
WALK = RUNS / "2026-12-17_kg_ablation"


def read(path):
    return json.loads(path.read_bytes())


def sample(out):
    if hashlib.sha256(V3.read_bytes()).hexdigest() != read(WALK / "run.json")["v3"]:
        raise ValueError("V3 file differs from the December study")
    out.mkdir(parents=True, exist_ok=False)
    auto, evidence, events = out / "auto", out / "evidence", out / "events"
    events.mkdir()
    env = dict(os.environ, AUTO_DIR=str(auto), KIN_EVIDENCE_DIR=str(evidence),
               KIN_EVENTS_DIR=str(events))
    for python, stage in (("evaluation/.venv/bin/python", "auto/fresh"),
                          (sys.executable, "evidence/challenge"), (sys.executable, "events/probe")):
        script = RUNS / f"2026-12-17_kin_{stage}.py"
        subprocess.run([python, str(script)], env=env, check=True)
    v3 = {q["id"]: q["question"] for q in read(V3)["questions"] if q["id"].startswith("V3_KIN_")}
    g8 = read(auto / "fresh_questions.json")
    g12 = read(evidence / "challenge_input/fresh_questions.json")
    probes = {p["unit"]: p["question"] for p in read(events / "probes.json")}
    if [len(t) for t in (v3, g8, g12, probes)] != [35, 8, 12, 6]:
        raise ValueError("Sample sizes differ from the December study")
    return v3 | g8 | g12 | probes, set(probes)


class ObservedClient:
    """Keep request digests for checking readings and repeated answer prompts."""

    def __init__(self, client):
        self.client = client
        self.keys = []

    async def post(self, url, **kwargs):
        if url != URL + "/chat/completions":
            raise ValueError(f"Unexpected endpoint {url}")
        self.keys.append(digest(kwargs["json"]))
        return await self.client.post(url, **kwargs)


async def run(out, questions, probes):
    if URL != "http://127.0.0.1:8010/v1":
        raise ValueError("Expected the local Gemma endpoint")
    async with session() as (client, original, solver):
        index = Episodes(solver.g, inputs()[1])
        sem = asyncio.Semaphore(4)
        first = out / "live.jsonl"
        failures = []

        async def record(key, operation, stream):
            try:
                result = await operation
            except Exception as exc:
                # Preserve the denominator and the other concurrent results.
                failures.append(key)
                result = {"qid": key, "error": type(exc).__name__}
                print(f"{key} failed: {exc}", file=sys.stderr, flush=True)
            print(json.dumps(result, ensure_ascii=False), file=stream, flush=True)

        async def one(key, text):
            async with sem:
                watch = ObservedClient(client)
                result = await question(watch, original, solver, index, text)
                result.update(qid=key, keys=watch.keys)
                print(key, result["method"], flush=True)
                return result

        with first.open("x", encoding="utf-8") as stream:
            await asyncio.gather(*(record(k, one(k, q), stream) for k, q in questions.items()))

        # Keep the first reading, card and branch. Reissue only the final model
        # requests after checking the retrieved order and exact prompt digest.
        async def again(row):
            key, text = row["qid"], row["question"]
            async with sem:
                raw = await retrieve("query", text, True)
                ids = raw["arms"].get("D1", raw["arms"]["N"])["ids"]
                sources = [raw["sources"][i] for i in ids]
                body = dict(OPTIONS, messages=build_messages(text, build_context(sources), row["full"]))
                if ids != row["passages"] or digest(body) != row["keys"][-1]:
                    raise ValueError(f"{key} has different sources or a different generation request")
                answer = await generate(client, text, sources, row["full"])
                print("repeat", key, flush=True)
                return dict(qid=key, answer=answer)

        with (out / "live2.jsonl").open("x", encoding="utf-8") as stream:
            rows = map(json.loads, first.read_text(encoding="utf-8").splitlines())
            await asyncio.gather(*(record(r["qid"], again(r), stream) for r in rows
                                   if r.get("method") == "generated" and r["qid"] not in probes))
        if failures:
            raise SystemExit(f"Incomplete responses for {sorted(failures)}. See the output files.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path, help="New output directory")
    parser.add_argument("--sample-only", action="store_true", help="Stop before model calls")
    args = parser.parse_args()
    items, probe_ids = sample(args.out)
    if not args.sample_only:
        asyncio.run(run(args.out, items, probe_ids))
