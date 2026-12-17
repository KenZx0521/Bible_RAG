"""Freeze first. Sample explicit maternal clauses in the text, without filtering on graph coverage."""
import asyncio
from collections import defaultdict
import hashlib
import json
import re
import sys

from anchors import HERE, OUT, load
from ask_checked import answer, session
from challenge import save
from reader import TEXT
from run import manifest

METHOD = ("design.md", "anchors.py", "links.py", "resolve.py", "verified.py", "ask_checked.py",
          "batch_check.py", "transfer.py")


def freeze():
    return {**manifest(), **{str(p.relative_to(HERE.parent)): hashlib.sha256(p.read_bytes()).hexdigest()
                            for p in map(HERE.joinpath, METHOD)}}


def sample():
    save(OUT / "freeze.json", freeze())
    prior = json.loads((OUT / "records.json").read_text())
    seen = "\n".join(r["question"] + "".join(r["card"].get("names", [])) for r in prior.values())
    candidates = defaultdict(list)
    for v in load(TEXT / "verse_units.jsonl"):
        if v["book_id"] not in ("1ki", "2ki", "2ch"):
            continue
        m = re.search(r"^([一-鿿]{2,6})登基.{0,60}他母親名叫([一-鿿]{2,6})，是(?:[一-鿿]{1,6}人)?([一-鿿]{2,6})的女兒", v["text"])
        if m and all(x not in seen for x in m.groups()):
            candidates[m[1]].append((m[2], m[3], v["unit_key"]))
    cases = []
    for name, rows in sorted(candidates.items()):
        if len({(a, b) for a, b, _ in rows}) != 1:
            continue
        q = f"猶大王{name}的母親叫什麼名字？她是誰的女兒？"
        cases.append(dict(question=q, mother=rows[0][0], parent=rows[0][1], units=[u for _, _, u in rows]))
    save(OUT / "transfer.json", cases)
    print(json.dumps(cases, ensure_ascii=False))


async def collect():
    assert json.loads((OUT / "freeze.json").read_text()) == freeze()
    path = OUT / "transfer.jsonl"
    done = {r["question"] for r in load(path)} if path.exists() else set()
    questions = [r["question"] for r in json.loads((OUT / "transfer.json").read_text())]
    async with session() as runtime:
        for q in questions:
            if q not in done:
                result = await answer(*runtime, q, compare=True)
                with path.open("a") as f:
                    print(json.dumps(result, ensure_ascii=False), file=f)
                print(q, result["method"])


if __name__ == "__main__":
    if sys.argv[1:] == ["collect"]:
        asyncio.run(collect())
    else:
        sample()
