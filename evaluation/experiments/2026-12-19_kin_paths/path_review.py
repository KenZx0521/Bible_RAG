"""Keep questions, keys and anonymous evidence packets outside the query runner."""
import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PREV = HERE.parent / "2026-12-19_semantic"
sys.path.insert(0, str(PREV))
from review import pairs, prev, read, csvrows, sha, Verses
from chapter_review import revised

OUT = Path("evaluation/results_kin_paths_20261219")
OLD = Path("evaluation/results_semantic_20261219")


def inputs(part):
    if part == "N":
        assert sha((HERE/"holdout.md").read_text()) == read(HERE/"freeze.json")["holdout"]
        rows = prev.panel(HERE)
        assert len(rows) == 42
        for item in rows:
            k = item["qid"]
            row = dict(item, cluster=item["group"])
            ref = (item["question"],item["answer"]+" "+" ".join(item["units"]))
            yield k, row, ref, read(OUT/"base"/(k+".json"))
        return
    assert part == "dev"
    meta = {r["qid"]:dict(r,grade=r["final"]) for r in csvrows(PREV/"regression.csv")}
    meta.update({r["qid"]:r for r in csvrows(PREV/"results.csv")
                 if r["arm"]=="new" and r["qid"].startswith("S")})
    assert len(meta)==365
    for subset in (revised(), pairs("S")):
        for k,_,ref,_,_ in subset:
            folder = OUT/"base" if k.startswith("S") else OLD/"final"
            row = read(folder/(k+".json"))
            assert sha(row["answer"])==meta[k]["answer_sha"] and prev.code(k,row)==meta[k]["id"]
            yield k,meta[k],ref,row


def matched(part):
    for k,item,ref,a in inputs(part):
        b = read(OUT/"candidate"/(k+".json"))
        assert a["question"]==b["question"]==ref[0]
        assert [s["id"] for s in a["sources"]]==[s["id"] for s in b["sources"]]
        yield k,item,ref,a,b


def pack(part, generator=matched, root=OUT, only_changed=False):
    dest = root / "anon" / part
    dest.mkdir(parents=True, exist_ok=True)
    batches = list(generator(part))
    rng = random.Random(20261219)
    rng.shuffle(batches)
    grid = Verses()
    total = packets = 0
    for k, item, (q,ref), a,b in batches:
        if (part=="dev" or only_changed) and a["answer"]==b["answer"]:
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
    assert len(list(dest.glob("*.txt")))==packets
    print(part, packets, total)


if __name__=="__main__":
    pack(sys.argv[1])
