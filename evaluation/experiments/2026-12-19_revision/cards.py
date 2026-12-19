"""Controlled final-card ablation, with all data frozen before generation."""
import asyncio
import json
import re
import random

from blind import CHECK, EVENT, read, packet
from reader import contexts
from run_revision import HERE, OUT, Session, generate, freeze, sha
from baseline import verify_method


def split(card):
    full = card["full"]
    if not full:
        return [""] * 4
    # Use the rendered text, not unexposed intermediate fields (notably A02).
    main, marker, anchors = full.partition("\n人物辨識所據經文\n")
    extra = marker + anchors
    rows, term, conclusion = main.partition("\n沿上述路徑推得\n")
    quotes = rows.partition("\n關係紀錄\n")[0]
    assert quotes == card["quotes"] and bool(term) == bool(card["terms"])
    arms = ["", quotes + extra, rows + extra, full]
    quoted = lambda x: [s for s in x.splitlines() if "　" in s]
    assert quoted(arms[1]) == quoted(arms[2]) == quoted(arms[3])
    assert not any("沿上述路徑推得" in x for x in arms[:3])
    return arms


def expression(proof):
    # The same verified clauses and references, with no access to gold labels.
    text, refs = proof["answer"].rsplit("（", 1)
    clauses = [s for s in text.split("。") if s]
    assert "。".join(clauses) + "。（" + refs == proof["answer"]
    assert len(refs[:-1].split("、")) == len(proof["units"])
    return ("請將下列已核對的事實和結論寫成完整答案。保留所有欄位及出處。\n"
            + "\n".join(f"事實 {i}　{c}" for i, c in enumerate(clauses, 1))
            + "\n出處　" + refs[:-1])


async def main():
    verify_method()
    directory = OUT / "cards"
    src = contexts("v3")
    archive, checked, events = [read(p) for p in (CHECK / "records.json", CHECK / "checked.json", EVENT / "records.json")]
    work = []
    for k, r in sorted(archive.items()):
        if r["dataset"] != "v3":
            continue
        card, q = r["card"], r["question"]
        for arm, block in zip(("sources","verses","relations","conclusion"), split(card), strict=True):
            work.append((k, arm, q, block, None))
        proof = events[k]["event"] or checked[k]
        if proof["answer"]:
            work.append((k, "verbalize", q, expression(proof), None))
            work.append((k, "direct", q, "", proof["answer"]))
    assert len(work) == 35 * 4 + 2 * 24
    random.Random(20261219).shuffle(work)
    async with Session(directory) as session:
        freeze(directory / "blocks.json", {k + "/" + arm: b for k, arm, _, b, _ in work})
        async def one(k, arm, q, block, direct):
            key, answer = (None, direct) if direct else await generate(session, q, src[k], block)
            card = archive[k]["card"]
            return dict(qid=k, arm=arm, key=key, answer=answer, chars=len(block),
                        status=card["status"], has_card=int(bool(card["full"])),
                        derived=int(bool(card.get("terms"))), edges=len(card.get("kinds", "")),
                        branch="event" if events[k]["event"] else "checked" if checked[k]["answer"] else "other")
        rows = await asyncio.gather(*(one(*w) for w in work))
        assert len(session.cache) == len({r["key"] for r in rows if r["key"]})
        freeze(directory / "answers.json", rows)
        packet("cards", rows, {"read":1903})
        print("final calls", len(session.cache))


if __name__ == "__main__":
    asyncio.run(main())
