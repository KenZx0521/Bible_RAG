"""Additional blind review for the chapter revision. Keep the previous comparison intact."""
import json
import random

from review import HERE, OUT, prev, pairs, read, sha, Verses


def revised():
    for part in ("dev","F"):
        for k,item,ref,_,a in pairs(part):
            b = read(OUT/"chapter"/(k+".json"))
            yield k,item,ref,a,b
    raw = (HERE/"chapter.md").read_text()
    assert read(HERE/"chapter_lock.json")["panel"]==sha(raw)
    rows = json.loads(raw.split(chr(96)*3+"json")[1].split(chr(96)*3)[0])
    assert len(rows)==16
    for r in rows:
        k = r["qid"]
        ref = (r["question"],r["answer"]+" "+" ".join(r["units"]))
        yield k,r,ref,read(OUT/"original"/(k+".json")),read(OUT/"chapter"/(k+".json"))


def pack():
    dest = OUT/"anon"/"chapter"
    dest.mkdir(exist_ok=True)
    items=list(revised())
    grid=Verses()
    rng=random.Random(20261219)
    rng.shuffle(items)
    packets=total=0
    for k,item,(question,ref),a,b in items:
        if not k.startswith("R") and a["answer"]==b["answer"]:
            continue
        assert a["question"]==b["question"]==question
        answers = sorted({prev.code(k,x):x["answer"] for x in (a,b)}.items())
        rng.shuffle(answers)
        verses = {}
        body = ["問　"+question, "參考　"+ref]
        for key,answer in answers:
            body.append("--- "+key+"\n"+answer)
            verses.update(grid.find(answer))
        body.append("節引原文\n"+"\n".join(f"{k} {v}" for k,v in verses.items()))
        packets += 1
        total += len(answers)
        (dest/f"{packets:02d}.txt").write_text("\n\n".join(body))
    print(packets,total)


if __name__=="__main__":
    pack()
