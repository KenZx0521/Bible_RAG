"""Retrospective audit. Never substitute these retries into either scored round."""
import asyncio
import csv
import hashlib
import json
import sys

import httpx

from anchors import HERE, MISS, OUT, SETS, data, digest, load, read_again, request
from evidence import inputs
from generate import MODEL, URL
from links import LinkedGraph
from resolve import Resolver
from transfer import freeze


def check_transfer():
    raw = load(OUT / "transfer.jsonl")
    cases = json.loads((OUT / "transfer.json").read_text())
    grades = json.loads((HERE / "transfer_scores.json").read_text())
    assert len(raw) == len(cases) == len(grades)
    for result, case, grade in zip(raw, cases, grades):
        assert case.items() <= grade.items()
        assert result["question"] == case["question"] and result["method"] == grade["method"]
        for arm in ("baseline", "answer"):
            assert hashlib.sha256(result[arm].encode()).hexdigest() == grade[arm + "_sha256"]


async def main(collect):
    assert freeze() == json.loads((OUT / "freeze.json").read_text())
    check_transfer()
    solver = Resolver(LinkedGraph(*inputs()))
    records = json.loads((OUT / "records.json").read_text())
    cache = {r["key"]: r for r in load(OUT / "readings.jsonl")}
    retry_path = OUT / "long_readings.jsonl"
    extended = {r["key"]: r for r in load(retry_path)} if retry_path.exists() else {}
    report = []
    async with httpx.AsyncClient(timeout=240, trust_env=False) as client:
        if collect:
            models = (await client.get(URL + "/models")).raise_for_status().json()["data"]
            assert any(m["id"] == MODEL and m["root"].endswith("ee0ef6023621cff504d758262d4e04895a5af4a2")
                       for m in models)
        for name in SETS:
            for k, q, s, initial, old in data(name):
                before = old["cards"]["full"]["status"]
                if before not in MISS:
                    continue
                body = request(q, s)
                row = cache[digest(body)]
                without, _ = solver.attach(q, s, initial)
                after, _ = solver.attach(q, s, initial, row["reading"])
                if k in records:
                    assert after["full"] == records[k]["card"]["full"]
                info = dict(qid=k, before=before, without_retry=without["status"],
                            finish=row["finish"], linked=after["status"], extended="", extended_card_change="")
                if row["finish"] == "length":
                    long = dict(body, max_tokens=2400)
                    key = digest(long)
                    if key not in extended:
                        if not collect:
                            raise ValueError("Run audit.py collect to fetch missing long readings")
                        extended[key] = await read_again(client, long)
                        with retry_path.open("a") as f:
                            print(json.dumps(extended[key], ensure_ascii=False), file=f)
                    retry = extended[key]
                    card, _ = solver.attach(q, s, initial, retry["reading"])
                    info.update(extended=retry["finish"], extended_card_change=int(card["full"] != after["full"]))
                report.append(info)
                print(*info.values())
    with (OUT / "audit.csv").open("w") as f:
        writer = csv.DictWriter(f, report[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(report)
    extra = [r for r in solver.g.changes if r["rule"] in {"shared_house", "birth_and_naming", "named_sons",
                                                           "former_spouse", "other_spouse", "co_parents"}]
    (OUT / "extra_links.json").write_text(json.dumps(extra, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:] == ["collect"]))
