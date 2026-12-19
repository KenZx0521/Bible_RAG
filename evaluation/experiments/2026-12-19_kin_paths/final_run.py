"""Replay all seen inputs after the heading and conjunction fixes. No new model prompts."""
import asyncio
from pathlib import Path
import re

import replay_paths as first
import series_replay as series

engine,here,root = first.engine,first.HERE,series.out
read,save = first.read,first.save


def questions(_):
    paths=sorted((root/"candidate").glob("*.json"))
    assert len(paths)==431
    return {p.stem:read(p)["question"] for p in paths}


async def replay(http,part,arms):
    async def one(k,q):
        req=engine.QueryRequest(question=q,top_k=5,use_graph=True,graph_strategies=engine.STRATEGIES,
            use_keyword_slot=True,fusion_alpha=.3,include_context=True,use_r3_evidence=True,
            use_local_kin=True,use_kin_witness=True,use_kin_semantics=True,use_kin_paths=True)
        res=await engine.rag_query(req)
        row=dict(qid=k,question=q,calls=engine.CURRENT.get(),**res.model_dump(exclude_none=True))
        assert res.sources and not res.retrieval_stats.strategy_errors
        a=read(root/"candidate"/(k+".json"))
        assert [s["id"] for s in a["sources"]]==[s["id"] for s in row["sources"]]
        assert a["calls"]==row["calls"],k
        if "event_choice" in a:
            row["event_choice"]=a["event_choice"]
        if a["answer"]!=row["answer"]:
            assert re.sub(r" 【[^【】]+】(?=」【)", "", a["answer"])==row["answer"], k
            print("heading removed",k,flush=True)
        return row
    (root/"final").mkdir(exist_ok=True)
    await first.run(http,part,["final"],replay_one=one)


if __name__=="__main__":
    sha=engine.collect.sha
    save(here/"final_lock.json",dict(code=engine.version(),series=sha(here/"series_lock.json"),
        patch=sha(here/"audit.patch"),runner=sha(Path(__file__))))
    engine.questions,engine.run,engine.OUT,engine.HERE=questions,replay,root,here
    asyncio.run(engine.main("audit",[]))
