"""Separate raw answers from randomized case files for local review."""
import json
from pathlib import Path
import random
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent.parent/'2026-12-19_revision'))
from blind import truth, Verses, sha, csvrows, read

HERE = Path(__file__).resolve().parent
OUT = Path("evaluation/results_grounding_20261219")


def panel(group):
    if group=="H":
        content=(HERE/"holdout.md").read_text()
        assert sha(content)=="2602fa5b53a3df63de599c28b4bce020784ad9940c5debf0325caf89e2953c10"
        data=json.loads(content.split("```json")[1].split("```")[0])
        batch={r["qid"]:(r["question"],r["answer"]+" "+' '.join(r['units'])) for r in data}
    else:
        batch={k:v for k,v in truth().items() if k.startswith("V3_"+group+"_") or (group=="P" and k.startswith("P"))}
    assert len(batch)==dict(DIS=39,KIN=35,MH=40,TO=40,P=34,H=35)[group]
    return batch


def pack(group):
    folder=OUT/"review"/group
    folder.mkdir(parents=True,exist_ok=True)
    rng=random.Random(20261220)
    keys=list(panel(group).items())
    rng.shuffle(keys)
    grid=Verses()
    ids=[]
    for i,(k,(q,ref)) in enumerate(keys,1):
        arms=['base','candidate'] if group=="H" else ['base','candidate','D1','enhanced']
        answers={}
        for a in arms:
            row=read(OUT/a/(k+".json"))
            assert q==row["question"]
            answer=row['answer']
            code=sha(k+'\0'+answer)[:12]
            answers[code]=answer
            ids.append(dict(arm=a,qid=k,id=code,sha=sha(answer)))
        items=list(answers.items())
        rng.shuffle(items)
        verses={}
        text=[f'問　{q}',f'參考　{ref}']
        for code,answer in items:
            text.append('--- '+code+'\n'+answer)
            verses.update(grid.find(answer))
        text.append('經文\n'+'\n'.join(f'{unit} {body}' for unit,body in verses.items()))
        (folder/f"{i:02d}.txt").write_text('\n\n'.join(text))
    (OUT/"review"/(group+".json")).write_text(json.dumps(ids,indent=2))
    print(group,len(keys),len({r['id'] for r in ids}))


if __name__=="__main__":
    for group in sys.argv[1:]:
        pack(group)
