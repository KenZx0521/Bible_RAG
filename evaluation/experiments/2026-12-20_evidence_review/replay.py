"""Run optional checks with the published D1 retrieval and original answer held fixed."""
import asyncio
from collections import Counter
import csv
import hashlib
import json
import os
from pathlib import Path
from unittest.mock import patch

from ragcommon import routing
from utils import evidence_review, llm

HERE = Path(__file__).resolve().parent
OUT = Path(os.environ.get("REVIEW_DIR", "evaluation/results_evidence_review_20261220"))
D1 = Path("evaluation/results_revision_20261219/v3")
SOURCES = Path("evaluation/results_kg_ablation_20261217/v3.jsonl")
QUESTIONS = Path("/mnt/ollama-data/bible_rag_store/reports/complex_v3_20261206/final/questions_v3.json")
BUILD = "b20261218_cea0f690"


def sha(s):
    return hashlib.sha256(s.encode()).hexdigest()


def read(path):
    return json.loads(path.read_text())


def write(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2))


def cases():
    src = {r["qid"]: r for r in map(json.loads, SOURCES.read_text().splitlines())}
    questions = {r["id"]: r["question"] for r in read(QUESTIONS)["questions"]}
    grades = {r["qid"]: r for r in csv.DictReader((HERE.parent / "2026-12-19_revision/scores.csv").open())
              if r["run"] == "v3" and r["arm"] == "D1"}
    assert len(questions) == 154 and questions.keys() == grades.keys() == src.keys()
    for r in read(D1 / "answers.json"):
        if r["arm"] != "D1":
            continue
        qid = r["qid"]
        raw = src[qid]
        assert r["sources"] == raw["arms"].get("D1", raw["arms"]["N"])["ids"]
        assert sha(r["answer"]) == grades[qid]["answer_sha256"]
        yield qid, questions[qid], r, [raw["sources"][i] for i in r["sources"]]


async def main():
    assert os.environ["RAG_BUILD_ID"] == BUILD
    lexicon = routing.parse_lexicon(read(Path(os.environ["CONTRACTS_ROOT"]) / BUILD / "routing_lexicon.json"))
    client = llm.get_llm_client()
    assert client.provider_name == "vLLM (google/gemma-4-E4B-it)"
    generate = client.chat_json
    gate = asyncio.Semaphore(8)
    stats = Counter()

    async def cached(**kwargs):
        key = sha(json.dumps(kwargs, sort_keys=True))
        path = OUT / "d1_cache" / (key + ".json")
        if path.exists():
            row = read(path)
            assert row["params"] == kwargs
            return row["output"]
        raw = await generate(**kwargs)
        write(path, {"params": kwargs, "output": raw})
        return raw

    async def one(qid, question, r, sources):
        async with gate:
            answer = r["answer"]
            audit = dict(status="direct", calls=0)
            if r["method"] == "generated" and answer:
                answer, audit = await evidence_review.check(
                    question, answer, sources, lexicon, entities=True, subquestions=True)
            assert (answer != r["answer"]) == (audit["status"] == "corrected")
            row = dict(question=question, answer=answer, draft=r["answer"], audit=audit, sources=r["sources"])
            write(OUT / "d1" / (qid + ".json"), row)
            stats[audit.get("method", ""), audit["status"]] += 1
            if answer != r["answer"]:
                print(qid, answer.replace("\n", " ")[:160], flush=True)

    with patch.object(client, "chat_json", cached):
        await asyncio.gather(*(one(*args) for args in cases()))
    print(stats)
    assert sum(stats.values()) == 154


if __name__ == "__main__":
    asyncio.run(main())
