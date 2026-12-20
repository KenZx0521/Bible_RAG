"""Check isolation of both query options on the same D1 drafts. Cache reads only."""
import asyncio
import json
import os
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from replay import BUILD, OUT, cases, evidence_review, llm, read, routing, sha


async def main():
    lexicon = routing.parse_lexicon(read(Path(os.environ["CONTRACTS_ROOT"]) / BUILD / "routing_lexicon.json"))
    cache_misses = []
    counts = Counter()

    async def cached(**kwargs):
        key = sha(json.dumps(kwargs, sort_keys=True))
        path = OUT / "d1_cache" / (key + ".json")
        if not path.exists():
            cache_misses.append(key)
            raise RuntimeError("Cache miss")
        item = read(path)
        assert item["params"] == kwargs
        return item["output"]

    with patch.object(llm.get_llm_client(), "chat_json", cached):
        for qid, question, original, sources in cases():
            full = read(OUT / "d1" / (qid + ".json"))
            for label, names, parts in [("off", False, False), ("entity", True, False),
                                        ("parts", False, True), ("both", True, True)]:
                answer = original["answer"]
                calls = 0
                if original["method"] == "generated" and answer:
                    answer, audit = await evidence_review.check(
                        question, answer, sources, lexicon, entities=names, subquestions=parts)
                    calls = audit["calls"]
                    if label == "both":
                        assert audit == full["audit"], qid
                counts[label, "questions"] += 1
                counts[label, "calls"] += calls
                branch = "parts" if full["audit"].get("method") == "parts" else "entity"
                expected = full["answer"] if label in ("both", branch) else original["answer"]
                assert answer == expected, (label, qid)
                if answer != original["answer"]:
                    counts[label, "changed"] += 1
                    print(label, qid)
    assert not cache_misses
    print(counts)


if __name__ == "__main__":
    asyncio.run(main())
