"""Read a kinship query from text and retrieved passages only. Never load answer fields into the model."""
import asyncio
import hashlib
import json
import os
import re
import time
from pathlib import Path

import httpx
from generate import MODEL, OPTIONS, OUT as PREVIOUS, STORE, URL, build_context

HERE = Path(__file__).resolve().parent
ROOT = Path(os.getenv("AUTO_DIR", "evaluation/results_kin_auto_20261217"))
V3 = STORE / "reports/complex_v3_20261206/final/questions_v3.json"
GRAPH = STORE / "layers/graph/graph@46c0eefacbf2"
TEXT = STORE / "layers/text/text@247eafe44b02"

GATE = re.compile(r"親屬|親戚|血緣|家譜|[父母祖孫]|兒子|子女|女兒|兄弟|姊妹|姐妹|哥哥|弟弟|妹妹|姊姊|妻|丈夫|媳|叔|伯父|姑丈|[什甚]麼人|[什甚]麼關係")


def relevant(question):
    return bool(GATE.search(re.sub("「[^」]*」|『[^』]*』", "", question)))


def load(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def digest(payload):
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def existing():
    assert hashlib.sha256(V3.read_bytes()).hexdigest() == json.loads((PREVIOUS / "run.json").read_text())["v3"]
    return {q["id"]: q["question"] for q in json.loads(V3.read_text())["questions"]}


def contexts(name):
    path = PREVIOUS / "v3.jsonl" if name == "v3" else ROOT / "fresh.jsonl"
    result = {}
    for r in load(path):
        ids = r["arms"].get("D1", r["arms"]["N"])["ids"]
        result[r["qid"]] = [r["sources"][i] for i in ids]
    return result


def read_questions(name):
    return existing() if name == "v3" else json.loads((ROOT / "fresh_questions.json").read_text())


SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "kind": {"type": "string", "enum": ["pair", "relative", "none"]},
        "first": {"type": "string"}, "first_unit": {"type": "string"},
        "second": {"type": "string"}, "second_unit": {"type": "string"},
        "steps": {"type": "array", "maxItems": 4, "items": {
            "type": "string", "enum": ["父", "母", "親", "子", "女", "配", "手足"]}},
    },
    "required": ["kind", "first", "first_unit", "second", "second_unit", "steps"],
}

TASK = """只將問題轉成親屬查詢，不要解答。若問兩人關係，kind=pair，first、second 填關係兩端的人名，steps=[]。若問題問甲是乙的甚麼人，first 是甲，second 是乙。問甲的父親和乙的關係，請找出父親本人的名字。若問一組兄弟和另一人，取其中一位兄弟。
若問某位親人叫甚麼名字，kind=relative，first 填起始人物，second 留空，steps 填從此人往被問者走的每一步。例：甲的外祖父是誰，填甲及 ["母","父"]；甲的祖母是誰，填甲及 ["父","母"]。有附加問句，先處理第一個要找的親屬，不把身分或籍貫當作另一路徑。
人名要抄自問題或經文中能識別此人的稱呼，不帶頭銜。first_unit、second_unit 各填含該人的段落序號和節號，如 2:13；名字只在問題中寫出而沒有出處就留空。別把同名者混成一人。無法辨明、只談事件或時間、只問同名者是否一人、並非問親屬都填 none，其他欄留空。只輸出 JSON。"""


def payload(question, sources):
    prompt = build_context(sources) + "\n\n問題：" + question
    return {**OPTIONS, "max_tokens": 3500, "messages": [
        {"role": "system", "content": TASK}, {"role": "user", "content": prompt}],
        "response_format": {"type": "json_schema", "json_schema": {"name": "query", "schema": SCHEMA}}}


async def main(name):
    ROOT.mkdir(exist_ok=True, parents=True)
    path = ROOT / (name + "_readings.jsonl")
    done = {r["qid"]: r for r in load(path)} if path.exists() else {}
    qs, src = read_questions(name), contexts(name)
    assert qs.keys() == src.keys()
    tasks = {k: payload(q, src[k]) for k, q in qs.items() if relevant(q)}
    print("Questions", len(qs), "routed", len(tasks), "cached", len(done))
    gate = asyncio.Semaphore(4)
    async with httpx.AsyncClient(timeout=240, trust_env=False) as client:
        models = (await client.get(URL + "/models")).raise_for_status().json()["data"]
        assert any(m["id"] == MODEL and m["root"].endswith("ee0ef6023621cff504d758262d4e04895a5af4a2")
                   for m in models)

        async def ask(k, body):
            key = digest(body)
            if k in done:
                assert done[k]["key"] == key
                return
            async with gate:
                start = time.monotonic()
                response = (await client.post(URL + "/chat/completions", json=body)).raise_for_status().json()
                choice = response["choices"][0]
                query = json.loads(choice["message"]["content"]) if choice["finish_reason"] == "stop" else None
                row = dict(qid=k, key=key, query=query, elapsed=round(time.monotonic()-start, 2),
                           usage=response["usage"], finish=choice["finish_reason"])
                with path.open("a") as f:
                    print(json.dumps(row, ensure_ascii=False), file=f)
                done[k] = row
                if len(done) % 10 == 0:
                    print("Read", len(done))
        await asyncio.gather(*(ask(k, body) for k, body in tasks.items()))
        assert done.keys() == tasks.keys()
        print("Finished", len(done))


if __name__ == "__main__":
    import sys
    asyncio.run(main(sys.argv[1]))
