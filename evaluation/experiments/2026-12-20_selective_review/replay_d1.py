"""Replay the same 154 drafts with both policies. No fresh completions."""
import asyncio
import json
import os
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from replay import BUILD, OUT as PREVIOUS, cases, evidence_review, llm, read, routing, sha, write

OUT = Path("evaluation/results_selective_review_20261220")


async def main():
    assert os.environ["RAG_BUILD_ID"] == BUILD
    lexicon = routing.parse_lexicon(read(Path(os.environ["CONTRACTS_ROOT"]) / BUILD / "routing_lexicon.json"))
    stats = Counter()
    errors = []
    requests = []

    async def cached(**kwargs):
        key = sha(json.dumps(kwargs, sort_keys=True))
        requests.append(key)
        try:
            item = read(PREVIOUS / "d1_cache" / (key + ".json"))
            assert item["params"] == kwargs
            return item["output"]
        except Exception as exc:
            errors.append((key, exc))
            raise

    with patch.object(llm.get_llm_client(), "chat_json", cached):
        for qid, q, row, sources in cases():
            paired = read(PREVIOUS / "d1" / (qid + ".json"))
            assert q == paired["question"] and row["answer"] == paired["draft"]
            for selective in (False, True):
                answer, audit = row["answer"], dict(status="direct", calls=0)
                requests.clear()
                if row["method"] == "generated" and answer:
                    answer, audit = await evidence_review.check(
                        q, answer, sources, lexicon, entities=True, subquestions=True, selective=selective)
                assert not errors and audit["calls"] == len(requests), (qid, errors)
                if not selective:
                    assert paired["answer"] == answer and paired["audit"] == audit
                    original_calls = requests.copy()
                    continue
                assert requests == original_calls[:len(requests)]
                if answer != paired["answer"]:
                    print(qid, audit, answer[:150])
                stats["questions"] += 1
                stats[audit.get("method", "-")] += 1
                stats["before"] += paired["audit"]["calls"]
                stats["after"] += audit["calls"]
                write(OUT / "d1" / (qid + ".json"), dict(question=q, answer=answer, draft=paired["draft"],
                      audit=audit, sources=paired["sources"], requests=requests))
    assert stats["questions"] == 154 and stats["before"] == 141
    print(stats)


if __name__ == "__main__":
    asyncio.run(main())
