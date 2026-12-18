"""Post-hoc check of A/B disagreements. Never replace the first-run scores."""
import asyncio
import csv
import json
from unittest.mock import patch

import replay
import sample
from score import key


async def main():
    with (sample.HERE / "pairs.tsv").open() as stream:
        selected = [r["qid"] for r in csv.DictReader(stream, delimiter="\t") if r["A_ok"] != r["B_ok"]]
    original, run = replay.OUT, replay.run
    folder = original / "repeat"

    async def subset(http, questions):
        await run(http, {k: questions[k] for k in selected})

    with patch.object(replay, "OUT", folder), patch.object(replay, "run", subset):
        await replay.main()
    assert (folder / "run.json").read_bytes() == (original / "run.json").read_bytes()
    for qid in selected:
        before, after = [json.loads((d / f"{qid}.json").read_text()) for d in (original, folder)]
        for arm in "AB":
            old, new = before[arm], after[arm]
            assert old["ids"] == new["ids"] and old["route"] == new["route"]
            text = new["answer"]
            print(qid, arm, key(qid, text)[:8], "same" if text == old["answer"] else " ".join(text.split()))


if __name__ == "__main__":
    asyncio.run(main())
