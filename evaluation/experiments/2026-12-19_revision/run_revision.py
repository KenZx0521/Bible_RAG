"""Answer each retrieval result with the original, question-driven research pipeline."""
import asyncio
import hashlib
import json
import os
import random
import sys
from pathlib import Path

import httpx
from anchors import MISS, request
from baseline import verify_method
from episodes import Episodes
from event_query import resolve_event
from evidence import EvidenceGraph, inputs
from generate import MODEL, OPTIONS, OUT as ARCHIVE, URL, build_context, build_messages
from links import LinkedGraph
from reader import V3, digest, existing, load, payload, relevant
from resolve import Resolver
from run import Grounded
from utils.citations import fix_block_chapters
from verified import verify

HERE = Path(__file__).resolve().parent
OUT = Path(os.environ.get("REVISION_DIR", "evaluation/results_revision_20261219"))
REV = "ee0ef6023621cff504d758262d4e04895a5af4a2"


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def freeze(path, value):
    content = json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)
    if path.exists() and path.read_text() != content:
        raise ValueError(f"Input or results changed, choose a new REVISION_DIR for {path}")
    path.write_text(content)


class Session:
    def __init__(self, directory):
        self.directory = directory
        directory.mkdir(parents=True, exist_ok=True)
        self.limiter = asyncio.Semaphore(12)
        self.jobs = {}
        self.path = directory / "calls.jsonl"
        saved = load(self.path) if self.path.exists() else []
        self.cache = {r["key"]: r for r in saved}
        assert len(self.cache) == len(saved)
        for row in saved:
            assert sha(row["content"]) == row["hash"]

    async def __aenter__(self):
        self.client = httpx.AsyncClient(timeout=600, trust_env=False)
        assert URL == "http://127.0.0.1:8010/v1"
        models = (await self.client.get(URL + "/models")).raise_for_status().json()["data"]
        root = next(m["root"] for m in models if m["id"] == MODEL)
        assert root.endswith(REV)
        freeze(self.directory / "model.json", dict(root=root, **OPTIONS))
        return self

    async def __aexit__(self, *args):
        await self.client.aclose()

    async def call(self, body, stage):
        key = digest(body)
        if key not in self.jobs:
            self.jobs[key] = asyncio.create_task(self.run(key, body, stage))
        row = await self.jobs[key]
        assert row["stage"] == stage
        return row

    async def run(self, key, body, stage):
        if key in self.cache:
            return self.cache[key]
        async with self.limiter:
            response = await self.client.post(URL + "/chat/completions", json=body)
            raw = response.raise_for_status().json()
            choice = raw["choices"][0]
            finish = choice["finish_reason"]
            assert finish in ("stop", "length")
            content = choice["message"].get("content") or ""
            record = dict(stage=stage, key=key, content=content, hash=sha(content),
                          finish=finish, usage=raw["usage"], request_id=raw["id"])
            with self.path.open("a") as f:
                print(json.dumps(record, ensure_ascii=False), file=f)
            self.cache[key] = record
            if len(self.cache) % 10 == 0 or finish != "stop":
                print(self.path, len(self.cache), stage, finish, flush=True)
            return record


async def generate(session, q, src, block):
    call = await session.call(dict(OPTIONS, messages=build_messages(q, build_context(src), block)), "final")
    answer = fix_block_chapters(call["content"], src, q) if call["finish"] == "stop" else ""
    return call["key"], answer


def pipeline():
    verify_method()
    corpus, rulers = inputs()
    original = Grounded(EvidenceGraph(corpus, rulers))
    solver = Resolver(LinkedGraph(corpus, rulers))
    return original, solver, Episodes(solver.g, rulers)


async def answer(session, runtime, qid, arm, q, retrieved):
    original, solver, index = runtime
    ids = retrieved["arms"].get(arm, retrieved["arms"]["N"])["ids"]
    src = [retrieved["sources"][i] for i in ids]
    calls = []
    first = extra = None
    if relevant(q):
        row = await session.call(payload(q, src), "read")
        calls.append(row["key"])
        if row["finish"] == "stop":
            first = json.loads(row["content"])
    if original.render(q, src, first)["status"] in MISS:
        row = await session.call(request(q, src), "retry")
        calls.append(row["key"])
        extra = json.loads(row["content"]) if row["finish"] == "stop" else {}
    card, used = solver.attach(q, src, first, extra)
    checked = verify(solver, q, src, used, card)
    event = resolve_event(index, solver, q, src, card)
    method = "event" if event else "checked" if checked["answer"] else "generated"
    proof = event or checked
    if method == "generated":
        key, text = await generate(session, q, src, card["full"])
        calls.append(key)
    else:
        text = proof["answer"]
    units = list(dict.fromkeys([*card.get("units", []), *card.get("anchor_units", []),
                                *proof.get("units", [])]))
    return dict(qid=qid, arm=arm, sources=ids, units=units, method=method, status=card["status"],
                reason=event["kind"] if event else checked["reason"], calls=calls, card=card,
                event=event, checked=checked, answer=text, answer_sha=sha(text))


async def run(name):
    directory = OUT / name
    directory.mkdir(exist_ok=True, parents=True)
    if name == "v3":
        questions = existing()
        records = ARCHIVE / "v3.jsonl"
        arms = ("N", "L0", "D1")
        assert len(questions) == 154
        source = V3
    else:
        assert name == "pilot"
        source = HERE / "pilot.json"
        questions = {x["qid"]: x["question"] for x in json.loads(source.read_text())}
        records = directory / "sources.jsonl"
        arms = ("D1",)
    rows = {r["qid"]: r for r in load(records)}
    assert rows.keys() == questions.keys() and len(rows) == len(load(records))
    paths = [source, records, HERE / "design.md", HERE / "run_revision.py",
             Path("backend/utils/generator.py"), Path("backend/utils/citations.py")]
    freeze(directory / "inputs.json", {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in paths})
    runtime = pipeline()
    async with Session(directory) as session:
        work = [(k, a) for k in questions for a in arms]
        random.Random(20261219).shuffle(work)
        results = await asyncio.gather(*(answer(session, runtime, k, a, questions[k], rows[k]) for k, a in work))
        assert session.cache.keys() == {key for r in results for key in r["calls"]}
        freeze(directory / "answers.json", sorted(results, key=lambda r: (r["qid"], r["arm"])))
        print(len(results), "conditions", len(session.cache), "distinct calls")


if __name__ == "__main__":
    asyncio.run(run(sys.argv[1]))
