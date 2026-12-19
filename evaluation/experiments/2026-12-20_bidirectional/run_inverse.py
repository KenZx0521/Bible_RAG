"""Run old and new queries without passing IDs, keys, or evaluation metadata to the API."""
import asyncio
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"2026-12-19_grounding"))
import run as engine

OUT = Path(os.environ.get("BIDIRECTIONAL_DIR","evaluation/results_bidirectional_20261220"))
OLD = Path("evaluation/results_semantic_plan_20261220/candidate")
read, save, run = engine.read, engine.save, engine.run


def fingerprint():
    sha = engine.collect.sha
    return dict(code=engine.version(), panel=sha(HERE/"holdout.md"), driver=sha(Path(__file__)),
                plan=sha(HERE/"plan.md"), engine=sha(Path(engine.__file__)),
                previous=sha(HERE.parent/"2026-12-20_semantic_plan/freeze.json"))


def questions(part):
    if part == "dev":
        rows = {p.stem:read(p)["question"] for p in sorted(OLD.glob("*.json"))}
        assert len(rows) == 685
        return rows
    assert part=="holdout" and read(HERE/"freeze.json")==fingerprint()
    rows=json.loads((HERE/"holdout.md").read_text().split(chr(96)*3+"json")[1].split(chr(96)*3)[0])
    assert len(rows)==len({x["qid"] for x in rows})==36
    assert all(not (OLD/(r["qid"]+".json")).exists() for r in rows)
    old=set(questions("dev").values())
    assert len({r["question"] for r in rows}-old)==36
    result = {r["qid"]: r["question"] for r in rows}
    for group in {r["group"] for r in rows}:
        assert sorted(r["eligible"] for r in rows if r["group"]==group)==["control","forward","reverse"]
    return result


async def matched(http,part,arms):
    for arm in arms:
        async def one(k,q):
            req=engine.QueryRequest(question=q,top_k=5,use_graph=True,graph_strategies=engine.STRATEGIES,
                use_keyword_slot=True,fusion_alpha=.3,include_context=True,use_r3_evidence=True,
                use_local_kin=True,use_kin_witness=True,use_kin_semantics=True,use_kin_paths=True,
                use_kin_extract=True,use_kin_bridge=True,use_answer_verify=True,use_answer_parts=True,
                use_answer_roles=True, use_semantic_plan=True, use_bidirectional_kin=arm=="candidate")
            assert req.use_bidirectional_kin==(arm=="candidate")
            res=await engine.rag_query(req)
            assert res.sources and not res.retrieval_stats.strategy_errors and "生成回答時發生錯誤" not in res.answer
            row=dict(qid=k, question=q, calls=engine.CURRENT.get(), **res.model_dump(mode="json", exclude_none=True))
            if arm=="base":
                return row
            prev=read((OLD if part=="dev" else OUT/"base")/(k+".json"))
            assert [s["id"] for s in row["sources"]]==[s["id"] for s in prev["sources"]],k
            audit=row["retrieval_stats"].get("bidirectional_kin",{})
            assert [s.get("context") for s in row["sources"]]==[s.get("context") for s in prev["sources"]], k
            assert row["retrieval_stats"].get("answer_verification")==prev["retrieval_stats"].get("answer_verification"),k
            assert row["retrieval_stats"].get("answer_parts")==prev["retrieval_stats"].get("answer_parts"),k
            assert row["retrieval_stats"].get("answer_roles")==prev["retrieval_stats"].get("answer_roles"),k
            assert row["retrieval_stats"].get("semantic_plan")==prev["retrieval_stats"].get("semantic_plan"),k
            assert row["calls"]==prev["calls"],k
            assert audit.get("draft_sha",engine.digest(row["answer"]))==engine.digest(prev["answer"]),k
            assert (prev["answer"]!=row["answer"])==(audit.get("status")=="corrected"),k
            if row["answer"]!=prev["answer"]:
                print(k, audit["status"], row["answer"][:110],flush=True)
            return row
        await run(http,part,[arm],replay_one=one)


if __name__=="__main__":
    part=sys.argv[1]
    assert part in ("dev","freeze","holdout")
    if part=="freeze":
        assert read(OUT/"candidate.json")["code"]==engine.version()
        assert len(list((OUT/"candidate").glob("*.json")))==685
        save(HERE/"freeze.json",fingerprint())
    else:
        engine.questions,engine.run,engine.OUT,engine.HERE=questions,matched,OUT,HERE
        asyncio.run(engine.main(part,["candidate"] if part=="dev" else ["base","candidate"]))
