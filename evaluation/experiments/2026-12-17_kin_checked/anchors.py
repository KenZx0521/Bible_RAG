"""Resolve a missed endpoint using a second, verse-indexed reading of D1."""
import asyncio
import json
import os
from pathlib import Path

import httpx

from generate import MODEL, OPTIONS, URL
from reader import ROOT as PREVIOUS, contexts, digest, load, payload, read_questions, relevant
from run import OUT as BASE
from solve import verses_of

HERE = Path(__file__).resolve().parent
OUT = Path(os.environ.get("KIN_CHECKED_DIR", "evaluation/results_kin_checked_20261217"))
SETS = ("v3", "fresh", "challenge")
MISS = {"first", "second"}
TASK = """從編號經節找出題目要詢問親屬關係的兩端。只填經文中逐字出現的人名及可辨識他的節號，不作答。
若問親人姓名，僅選出被追溯的人。若問兩人關係，依提問順序填兩人。問題只描述人物時，請用情節辨識，不能把旁人當成主角。
若問一組人的關係，可以填兩位成員，另填關係的另一端。若問某人的父親和他人的關係，請填父親本人。
未具名、無法判斷或找不到經文明文時留空。每一筆 person 不含頭銜，unit 必須是該人名實際出現的完整編號。"""
SCHEMA = {"type": "object", "additionalProperties": False, "properties": {
    field: {"type": "object", "properties": {"person": {"type": "string"}, "unit": {"type": "string"}},
            "required": ["person", "unit"], "additionalProperties": False}
    for field in ("first", "second", "member")}, "required": ["first", "second", "member"]}


def data(name):
    if name == "challenge":
        root = BASE / "challenge_input"
        questions = json.loads((root / "fresh_questions.json").read_text())
        sources = {}
        for r in load(root / "fresh.jsonl"):
            ids = r["arms"].get("D1", r["arms"]["N"])["ids"]
            sources[r["qid"]] = [r["sources"][i] for i in ids]
    else:
        root = PREVIOUS
        questions, sources = read_questions(name), contexts(name)
    filename = "v3" if name == "v3" else "fresh"
    reads = {r["qid"]: r for r in load(root / (filename + "_readings.jsonl"))}
    assert reads.keys() == {k for k, q in questions.items() if relevant(q)}
    details = json.loads((BASE / name / "details.json").read_text())
    for k, q in questions.items():
        if k in reads:
            assert reads[k]["key"] == digest(payload(q, sources[k]))
        yield k, q, sources[k], reads[k]["query"] if k in reads else None, details[k]


def verses(sources):
    return {v.unit: v.text for s in sources for v in verses_of(s)}


def request(q, sources):
    block = "\n".join(f"{u} {text}" for u, text in verses(sources).items())
    return {**OPTIONS, "max_tokens": 600, "chat_template_kwargs": {"enable_thinking": False},
            "messages": [{"role": "system", "content": TASK}, {"role": "user", "content": f"{block}\n問題：{q}"}],
            "response_format": {"type": "json_schema", "json_schema": {"name": "anchors", "schema": SCHEMA}}}


async def read_again(client, body):
    resp = (await client.post(URL + "/chat/completions", json=body)).raise_for_status().json()
    choice = resp["choices"][0]
    return dict(key=digest(body), finish=choice["finish_reason"], usage=resp["usage"],
                reading=json.loads(choice["message"]["content"]) if choice["finish_reason"] == "stop" else {})


async def main():
    OUT.mkdir(exist_ok=True, parents=True)
    path = OUT / "readings.jsonl"
    results = {r["key"]: r for r in load(path)} if path.exists() else {}
    tasks = {k: request(q, src) for name in SETS for k, q, src, _, old in data(name)
             if old["cards"]["full"]["status"] in MISS}
    async with httpx.AsyncClient(timeout=180, trust_env=False) as client:
        models = (await client.get(URL + "/models")).raise_for_status().json()["data"]
        assert any(m["id"] == MODEL and m["root"].endswith("ee0ef6023621cff504d758262d4e04895a5af4a2")
                   for m in models)
        sem = asyncio.Semaphore(4)

        async def one(k, body):
            async with sem:
                key = digest(body)
                if key not in results:
                    r = await read_again(client, body)
                    with path.open("a") as f:
                        print(json.dumps(r, ensure_ascii=False), file=f)
                    results[key] = r
                print(k, results[key]["reading"])

        await asyncio.gather(*(one(k, body) for k, body in tasks.items()))


if __name__ == "__main__":
    asyncio.run(main())
