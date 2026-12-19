"""Explore a fixed second evidence pass on development questions only."""
import asyncio
from pathlib import Path
import re
import httpx

from claim_review import review_messages
import excerpt
import sys
from run import read, save, OUT, HERE, generate, digest, json

QUOTES = "--excerpt" in sys.argv
CONDITION = ({"candidate":"quoted","enhanced":"D1quoted"} if QUOTES else
             {"candidate":"revised","enhanced":"D1review"})
JOBS = {}


async def revise(http):
    folder = OUT / ("quoted_cache" if QUOTES else "review_cache")
    folder.mkdir(exist_ok=True)
    gate = asyncio.Semaphore(24)
    cells=[]
    for left,right in CONDITION.items():
        (OUT/right).mkdir(exist_ok=True)
        for f in sorted((OUT/left).glob("V3_*.json")):
            r=read(f)
            dst=OUT/right/f.name
            g=r["retrieval_stats"].get("grounding",{}) if left=="candidate" else r
            if g.get("method")!="generated" or not r["calls"]:
                save(dst,dict(qid=r["qid"],question=r["question"],answer=r["answer"],key=None))
                continue
            draft=read(OUT/"cache"/(r["calls"][-1]+".json"))
            assert draft["kind"]=="final" and draft["finish"]=="stop"
            verses=None
            if QUOTES:
                messages,verses=excerpt.prompt(draft["params"]["messages"][-1]["content"])
                assert verses
            else:
                messages=review_messages(draft["params"]["messages"],r["answer"])
            params=dict(generate.OPTIONS,messages=messages)
            key=digest(json.dumps(params,sort_keys=True))
            assert key not in JOBS or JOBS[key]==params
            JOBS[key]=params
            cells.append((dst,r,key,verses))

    async def one(key,params):
        dst=folder/(key+".json")
        async with gate:
            if dst.exists():
                assert read(dst)["params"]==params
                return
            res=await http.post(generate.URL+"/chat/completions",json=params)
            answer=res.raise_for_status().json()
            item=answer['choices'][0]
            save(dst,dict(params=params,usage=answer["usage"],answer=item["message"].get("content") or "",
                          finish=item['finish_reason']))

    print(len(cells),"cells",len(JOBS),"requests",flush=True)
    for i,job in enumerate(asyncio.as_completed([one(k,v) for k,v in JOBS.items()]),1):
        await job
        if i%20==0:print(i,flush=True)
    for dst,r,key,verses in cells:
        reviewed=read(folder/(key+".json"))
        text=reviewed["answer"] if reviewed["finish"]=="stop" and reviewed["answer"].strip() else r["answer"]
        if QUOTES and reviewed["finish"]=="stop" and reviewed["answer"].strip():
            text=excerpt.render(text,verses)
        save(dst,dict(qid=r["qid"],question=r["question"],answer=text,key=key))
    print("all drafts checked")


async def main():
    assert generate.URL=="http://127.0.0.1:8010/v1"
    async with httpx.AsyncClient(timeout=300,trust_env=False) as http:
        models=(await http.get(generate.URL+"/models")).raise_for_status().json()["data"]
        assert next(m["root"] for m in models if m["id"]==generate.MODEL)==read(OUT/"candidate.json")["model"]
        await revise(http)


if __name__=="__main__":
    asyncio.run(main())
