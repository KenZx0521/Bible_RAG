"""Recheck the decision to accept a local answer after adding the synthetic conflict guards."""
import json
import os
import re
from pathlib import Path
from collections import Counter
from ragcommon import routing
from utils.kg import kin_local
from run import OUT,read,version
from blind import lines


def audit():
    old=read(OUT/'candidate.json')
    lex=routing.parse_lexicon(read(Path(os.environ["CONTRACTS_ROOT"])/old['build']/'routing_lexicon.json'))
    count=Counter()
    for f in sorted((OUT/'candidate').glob('*.json')):
        row=read(f)
        audit=row['retrieval_stats'].get('grounding')
        if not audit or audit["method"]=="graph_or_list":
            continue
        sources=[]
        for src in row['sources']:
            if src['id'] in audit['added']:
                continue
            raw=src["context"].partition("\n")[2]
            text=re.sub(r"(?m)^【[^】\n]+ [0-9]+:([0-9]+(?:-[0-9]+)?)】",r"**\1** ",raw)
            sources.append(dict(content=text,start_key=src.get('start_key')))
        local=kin_local.prove(row["question"],sources,lex)
        assert bool(local)==(audit["method"]=="local"),row["qid"]
        if local:
            assert local.text==row["aux_card"]["text"]
        count["live_checked"]+=1
        count["live_local"]+=int(bool(local))
    frozen={r["qid"]:r["sources"] for p in (Path("evaluation/results_kg_ablation_20261217/v3.jsonl"),
                               Path("evaluation/results_revision_20261219/pilot/sources.jsonl")) for r in lines(p)}
    for file in (OUT/"enhanced").glob("*.json"):
        r=read(file)
        if r["method"] in ("local","generated"):
            sources=[frozen[r["qid"]][i] for i in r["ids"]]
            local=kin_local.prove(r["question"],sources,lex)
            assert bool(local)==(r["method"]=="local")
            if local:
                assert local.text==r["answer"]
            count["d1_checked"]+=1
            count["d1_local"]+=int(bool(local))
    print(count)


if __name__=="__main__":
    audit()
