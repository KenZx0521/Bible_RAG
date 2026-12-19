"""Post-hoc F-only experiment. Change query eligibility after retrieval, never global graph routing."""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import patch

from routers import query
import replay
from transfer import questions

engine, out = replay.engine, replay.OUT


async def exercise(http, part, arms):
    async def one(k, q):
        prev = engine.read(out/"candidate"/(k+".json"))
        req = engine.QueryRequest(question=q,top_k=5,use_graph=True,graph_strategies=engine.STRATEGIES,
            use_keyword_slot=True,fusion_alpha=.3,include_context=True,use_r3_evidence=True,
            use_local_kin=True,use_kin_witness=True,use_kin_semantics=True)
        response = await query.rag_query(req)
        assert not response.retrieval_stats.strategy_errors
        row = dict(qid=k,question=q,calls=engine.CURRENT.get(),**response.model_dump(exclude_none=True))
        assert row["retrieval_stats"]["route_used"]=="R2"
        assert [s["id"] for s in row["sources"]]==[s["id"] for s in prev["sources"]]
        changed = prev["answer"] != row["answer"]
        if changed:
            assert row["retrieval_stats"]["grounding"]["method"] in ("semantic","witness","local")
            assert row["aux_card"]["evidence"]
            print(k,row["answer"].splitlines()[-1])
        else:
            assert row["calls"][-len(prev["calls"]):]==prev["calls"]
        return row
    # Only this research process sees the additional eligibility of completed R2 results.
    stage = query.graph_stage
    proxy = SimpleNamespace(ROUTES=stage.ROUTES | {"R2"},reads_kin=stage.reads_kin,read_kin=stage.read_kin)
    (out/"route").mkdir(exist_ok=True)
    with patch.object(query,"graph_stage",proxy):
        await replay.run(http,part,["route"],replay_one=one)


def subset(part):
    return {k:q for k,q in questions(part).items()
            if engine.read(out/"candidate"/(k+".json"))["retrieval_stats"]["route_used"]=="R2"}


if __name__=="__main__":
    engine.questions,engine.run,engine.OUT,engine.HERE = subset,exercise,out,replay.HERE
    asyncio.run(engine.main("transfer",[]))
