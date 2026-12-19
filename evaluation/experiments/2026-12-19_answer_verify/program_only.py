"""Post-hoc ablation. Suppress only the optional evidence read in a fresh query process."""
import asyncio
from unittest.mock import patch

import verify_run as driver
from utils import answer_verify

engine = driver.engine
OUT = driver.OUT
read = driver.read
HERE = driver.HERE


def inputs(part):
    assert part=="check" and read(HERE/"freeze.json")==driver.fingerprint()
    qs = {p.stem: read(p)["question"] for p in sorted((OUT/"candidate").glob("*.json"))}
    assert len(qs)==551
    return qs


async def ablation(http,part,arms):
    async def one(k,q):
        req = engine.QueryRequest(question=q,top_k=5,use_graph=True,graph_strategies=engine.STRATEGIES,
            use_keyword_slot=True,fusion_alpha=.3,include_context=True,use_r3_evidence=True,
            use_local_kin=True,use_kin_witness=True,use_kin_semantics=True,use_kin_paths=True,
            use_kin_extract=True,use_kin_bridge=True,use_answer_verify=True)
        res = await engine.rag_query(req)
        assert res.sources and not res.retrieval_stats.strategy_errors
        full = read(OUT/"candidate"/(k+".json"))
        method = full["retrieval_stats"].get("answer_verification",{}).get("status")
        target = full
        if method=="regenerated":
            base = OUT/"base"/(k+".json")
            target = read(base if base.exists() else driver.OLD/(k+".json"))
        assert res.answer==target["answer"], k
        assert [s.id for s in res.sources]==[s["id"] for s in full["sources"]], k
        calls = engine.CURRENT.get()
        assert calls==full["calls"][:len(full["calls"])-int(full["retrieval_stats"].get("answer_verification",{}).get("called",False))],k
        assert res.retrieval_stats.grounding==target["retrieval_stats"].get("grounding"), k
        return dict(qid=k,question=q,answer_sha=engine.digest(res.answer),calls=calls)
    async def no_supplement(*args):
        return None
    (OUT/"program").mkdir(exist_ok=True)
    with patch.object(answer_verify,"_complete",no_supplement):
        await driver.run(http,part,["program"],replay_one=one)


if __name__=="__main__":
    engine.OUT,engine.HERE,engine.run,engine.questions=OUT,HERE,ablation,inputs
    asyncio.run(engine.main("check",[]))
