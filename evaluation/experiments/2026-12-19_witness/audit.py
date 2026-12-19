"""Check new responses against the independent RCUV text layer and separate extra units."""
import re
from collections import Counter

from pack import HERE, Verses, code, read, runs, sha
from score import write


def normal(value):
    return " ".join(value.split())


def audit():
    grid = Verses()
    for part in ("dev","W","T"):
        for run, k, _, left, right in runs(part):
            if run != "backend":
                continue
            old = read(left / (k + ".json"))
            row = read(right / (k + ".json"))
            source = lambda r: [s["id"] for s in r["sources"]]
            assert source(old) == source(row)
            if row["answer"] == old["answer"]:
                assert row["calls"] == old["calls"]
                continue
            assert not row["calls"]
            keys = row["aux_card"]["evidence"]
            answer = row["answer"]
            cited = grid.find(answer)
            assert list(cited) == keys
            blocks = re.findall(r"「(.*?)」【([^】]+)】", answer)
            assert len(blocks) == len(keys)
            for unit, (quote, ref) in zip(keys, blocks):
                canonical = normal(grid.text[unit])
                assert normal(quote) == canonical and list(grid.find(ref)) == [unit]
                baseline = any(canonical in normal(s["context"]) for s in old["sources"])
                yield dict(part=part, qid=k, id=code(k,row), unit=unit, verse_sha=sha(canonical),
                           in_initial_context=int(baseline))


if __name__ == "__main__":
    rows = list(audit())
    print(Counter((r["part"],r["in_initial_context"]) for r in rows))
    write(HERE/"citations.csv", rows)
