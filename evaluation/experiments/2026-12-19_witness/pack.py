"""Pair by question, deduplicate by complete output, hide system labels from readers."""
import json
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
PREV = HERE.parent / "2026-12-19_grounding"
sys.path.insert(0, str(HERE.parent / "2026-12-19_revision"))
from blind import Verses, csvrows, read, sha, truth

OUT = Path("evaluation/results_witness_20261219")
OLD = Path("evaluation/results_grounding_20261219")


def panel(folder, part="W"):
    s = (folder / ("royal_probe.md" if part == "T" else "holdout.md")).read_text()
    if part == "T":
        assert sha(s) == read(HERE / "probe_lock.json")["q"]
    elif folder == HERE:
        assert sha(s) == read(HERE / "freeze.json")["holdout"]
    return json.loads(s.split(chr(96)*3 + "json")[1].split(chr(96)*3)[0])


def references(part):
    if part in ("W", "T"):
        papers, refs = panel(HERE, part), {}
    else:
        papers, refs = panel(PREV), truth()
    refs.update({r["qid"]: (r["question"], r["answer"] + " " + " ".join(r["units"])) for r in papers})
    return refs


def runs(part):
    if part in ("W", "T"):
        for row in panel(HERE, part):
            k = row["qid"]
            base = dict(group=part, cluster=row["group"], eligible=row["eligible"], kind=row["kind"])
            yield "backend", k, base, OUT/"base", OUT/"candidate"
    else:
        for row in csvrows(PREV / "results.csv"):
            k, arm = row["qid"], row["arm"]
            if arm == "D1local":
                yield "D1", k, row, OLD/arm, OUT/"D1"
            elif arm == ("base" if row["group"] == "H" else "local"):
                yield "backend", k, row, OLD/arm, OUT/"local"


def code(k, result):
    return sha(k + chr(0) + result["answer"])[:12]


def pack(part):
    dest = OUT / "anon" / part
    dest.mkdir(exist_ok=True, parents=True)
    refs = references(part)
    answers = {}
    for run, k, info, left, right in runs(part):
        a, b = (read(path / (k + ".json")) for path in (left, right))
        assert a["question"] == b["question"] == refs[k][0]
        if part == "dev" and a["answer"] == b["answer"]:
            continue
        for row in (a, b):
            answers.setdefault(k, {})[code(k, row)] = row["answer"]
    rng = random.Random(20261219)
    keys = sorted(answers)
    rng.shuffle(keys)
    grid = Verses()
    for i, k in enumerate(keys, 1):
        q, ref = refs[k]
        rows = sorted(answers[k].items())
        rng.shuffle(rows)
        verses = {}
        body = ["問　" + q, "參考　" + ref]
        for key, text in rows:
            body.append("--- " + key + "\n" + text)
            verses.update(grid.find(text))
        body.append("節引原文\n" + "\n".join(f"{u} {v}" for u, v in verses.items()))
        (dest / f"{i:02d}.txt").write_text("\n\n".join(body))
    print(part, len(keys), sum(map(len, answers.values())))


if __name__ == "__main__":
    pack(sys.argv[1])
