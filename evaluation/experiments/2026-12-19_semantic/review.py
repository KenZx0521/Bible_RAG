"""Deduplicate complete responses and blind reviewers to the method. Gold data stays here."""
import json
from pathlib import Path
import random
import sys

HERE = Path(__file__).resolve().parent
PREV = HERE.parent/"2026-12-19_witness"
sys.path.insert(0, str(PREV))
import pack as prev
from blind import Verses, read, csvrows, sha

OUT = Path("evaluation/results_semantic_20261219")


def pairs(part):
    if part == "dev":
        refs = prev.references("dev") | prev.references("W") | prev.references("T")
        meta = [r for r in csvrows(PREV/"results.csv") if r["run"]=="backend" and r["arm"]=="new"]
        assert len(meta)==283
    else:
        if part=="F":
            raw = (HERE/"transfer.md").read_text()
            assert sha(raw)==read(HERE/"transfer_lock.json")["questions"]
            meta = json.loads(raw.split(chr(96)*3+"json")[1].split(chr(96)*3)[0])
        else:
            assert sha((HERE/"holdout.md").read_text())==read(HERE/"freeze.json")["holdout"]
            meta = prev.panel(HERE)
            assert len(meta)==42
        refs = {r["qid"]:(r["question"],r["answer"]+" "+" ".join(r["units"])) for r in meta}
    for item in meta:
        k = item["qid"]
        file = k+".json"
        old = OUT/"base" if part!="dev" else prev.OUT/("candidate" if k.startswith(("W","T")) else "local")
        a,b = read(old/file), read(OUT/"candidate"/file)
        assert a["question"]==b["question"]==refs[k][0]
        yield k, item, refs[k], a, b


def pack(part):
    dest = OUT / "anon" / part
    dest.mkdir(exist_ok=True, parents=True)
    batches = list(pairs(part))
    rng = random.Random(20261219)
    rng.shuffle(batches)
    grid = Verses()
    total = packets = 0
    for k, item, (q,ref), a,b in batches:
        if part=="dev" and a["answer"]==b["answer"]:
            continue
        answers = sorted({prev.code(k,x):x["answer"] for x in (a,b)}.items())
        rng.shuffle(answers)
        verses = {}
        body = ["問　"+q, "參考　"+ref]
        for key,answer in answers:
            body.append("--- "+key+"\n"+answer)
            verses.update(grid.find(answer))
        body.append("節引原文\n"+"\n".join(f"{k} {v}" for k,v in verses.items()))
        packets += 1
        total += len(answers)
        (dest/f"{packets:02d}.txt").write_text("\n\n".join(body))
    print(part, packets, total)


if __name__=="__main__":
    pack(sys.argv[1])
