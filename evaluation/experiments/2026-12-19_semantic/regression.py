"""Final direction guard. Verify all previously run chapter cases, without reusing S."""
import asyncio
import json
from pathlib import Path

import replay

engine, out, here = replay.engine, replay.OUT, replay.HERE


def questions(_):
    qs = {p.stem:engine.read(p)["question"] for p in (out/"chapter").glob("*.json")}
    assert len(qs)==323 and not any(k.startswith("S") for k in qs)
    return qs


async def verify(http,part,arms):
    async def one(k,q):
        req=engine.QueryRequest(question=q,top_k=5,use_graph=True,graph_strategies=engine.STRATEGIES,
            use_keyword_slot=True,fusion_alpha=.3,include_context=True,use_r3_evidence=True,
            use_local_kin=True,use_kin_witness=True,use_kin_semantics=True)
        response=await engine.rag_query(req)
        row=dict(qid=k,question=q,calls=engine.CURRENT.get(),**response.model_dump(exclude_none=True))
        assert not response.retrieval_stats.strategy_errors
        before=engine.read(out/"chapter"/(k+".json"))
        assert [s["id"] for s in row["sources"]]==[s["id"] for s in before["sources"]]
        if row["answer"]!=before["answer"] or row["calls"]!=before["calls"]:
            old=engine.read(out/("original" if k.startswith("R") else "candidate")/(k+".json"))
            assert row["answer"]==old["answer"] and row["calls"]==old["calls"],k
            print("reverted",k,flush=True)
        return row
    (out/"final").mkdir(exist_ok=True)
    await replay.run(http,part,["final"],replay_one=one)


if __name__=="__main__":
    engine.save(here/"final_lock.json",dict(code=engine.version(),runner=engine.collect.sha(Path(__file__)),
                patch=engine.collect.sha(here/"direction.patch"),before=engine.collect.sha(here/"chapter_lock.json")))
    engine.OUT,engine.HERE,engine.questions,engine.run=out,here,questions,verify
    asyncio.run(engine.main("regression",[]))
