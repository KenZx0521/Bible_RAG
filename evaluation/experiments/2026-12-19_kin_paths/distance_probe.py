"""Counterfactual on J. Is a generation path available when a reader supplies both endpoints?

This is a component diagnostic on seen questions. Drop other requests, do not score whole answers.
No reranking, no further retrieval, no use in the served endpoint.
"""
import asyncio
import os
from pathlib import Path
import re

from path_review import HERE, read
from series_review import revision
from score import write
from ragcommon import routing
from utils.kg import kin_paths
from utils.kg.kin_paths import _people as solver_people

# Manual reading of questions, not the reference responses. Distance denotes
# transitions, including on J11 which originally asks about intermediate people.
ENDPOINTS = dict(J02=("以諾","該南"),J08=("以蘭","以法蓮"),J10=("俄備得","拿順"),
                 J11=("撒門","耶西"),J19=("約雅立","谷何西"),J20=("巴錄","示羅尼"),J22=("亞比玉","亞金"))


async def main():
    lex=routing.parse_lexicon(read(Path(os.environ["CONTRACTS_ROOT"])/"b20261218_cea0f690/routing_lexicon.json"))
    results=[]
    for k,item,(q,_),a,b in revision("J"):
        if item["eligible"]!="checked" or not re.search("幾代|幾輩",q):
            continue
        x,y=ENDPOINTS[k]
        assert x in q and y in q
        sources=[]
        for s in b["sources"]:
            raw = s["context"].partition("\n")[2]
            content=re.sub(r"(?m)^【[^】\n]+ [0-9]+:([0-9]+(?:-[0-9]+)?)】",r"**\1** ",raw)
            sources.append(dict(content=content,start_key=s["start_key"]))
        chapter=None
        if b["retrieval_stats"]["route_used"]=="R2":
            book,n={"J02":("gen",5),"J19":("neh",11),"J20":("neh",11)}[k]
            chapter=book,int(n)
        for joiner in ("和","與","、"):
            book=re.search("《[^》]+》",q)
            question=(book[0] if book else "")+f"{x}{joiner}{y}相隔幾代？"
            result=await kin_paths.prove(question,sources,lex,chapter=chapter)
            output=dict(qid=k,question=question,names="|".join(h.surface for h in solver_people(question, lex)),hops="",proof="",units="")
            if result:
                output.update(hops=len(result.card.text.split("答案：")[-1].split(" → "))-1,proof=result.kind,
                              units="|".join(result.card.evidence))
                print(k,result.card.text.split("答案：")[-1])
            results.append(output)
    assert {r["qid"] for r in results}==ENDPOINTS.keys()
    from utils.kg import kin_series
    import hashlib
    module=Path(kin_series.__file__)
    digest=hashlib.sha256(module.read_bytes()).hexdigest()
    versions={"series":"series_lock.json","final":"final_lock.json"}
    folder=next(f for f,name in versions.items() if read(HERE/name)["code"]["backend/utils/kg/kin_series.py"]==digest)
    write(HERE/folder/"distance.csv",results)


if __name__=="__main__":
    asyncio.run(main())
