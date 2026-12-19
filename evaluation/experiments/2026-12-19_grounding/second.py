"""Review each additional answer once, blind to the previous judgment and route."""
import json
import sys
import random
from pack import read, sha, OUT, HERE, Verses, panel


def extra(name):
    pointer="--excerpt" in sys.argv
    suffix="3" if pointer else "2"
    folder=OUT/"review"/(name+suffix)
    folder.mkdir(parents=True,exist_ok=True)
    old={r["id"] for r in read(OUT/"review"/(name+".json"))}
    if pointer:
        old.update(r["id"] for r in read(OUT/"review"/(name+"2.json")))
    rng=random.Random(2036 if pointer else 2035)
    keys=list(panel(name).items())
    rng.shuffle(keys)
    grid=Verses()
    index=[]
    count=0
    pending=set()
    for k,(q,ref) in keys:
        answers={}
        for arm in (("quoted","D1quoted") if pointer else ("revised","D1review")):
            row=read(OUT/arm/(k+".json"))
            assert row["question"]==q
            code=sha(k+"\0"+row["answer"])[:12]
            index.append(dict(qid=k,id=code,arm=arm,sha=sha(row["answer"])))
            if code not in old:
                answers[code]=row["answer"]
        if answers:
            count+=1
            pending.update(answers)
            items=list(answers.items())
            rng.shuffle(items)
            verses={}
            text=[f'問　{q}',f'參考　{ref}']
            for code,answer in items:
                text.append('--- '+code+'\n'+answer)
                verses.update(grid.find(answer))
            text.append('經文\n'+'\n'.join(f'{unit} {body}' for unit,body in verses.items()))
            (folder/f"{count:02d}.txt").write_text('\n\n'.join(text))
    (OUT/"review"/(name+suffix+".json")).write_text(json.dumps(index,indent=2))
    print(name,count,len(pending))


if __name__=="__main__":
    for name in ("DIS","KIN","MH","TO"):
        extra(name)
