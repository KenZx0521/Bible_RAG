"""Paired full backend replay. A query receives no labels or panel identifiers."""
import asyncio
import json
import os
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"2026-12-19_grounding"))
import run as engine
from utils.kg.kin_extract import _INSTRUCTION

OUT=Path(os.environ.get("EXTRACT_DIR","evaluation/results_kin_extract_20261219"))
OLD=Path("evaluation/results_kin_paths_20261219/series/final")
read,save,run=engine.read,engine.save,engine.run


def fingerprint():
    sha=engine.collect.sha
    return dict(code=engine.version(),panel=sha(HERE/"holdout.md"),driver=sha(Path(__file__)),
                plan=sha(HERE/"plan.md"),engine=sha(Path(engine.__file__)),
                previous=sha(HERE.parent/"2026-12-19_kin_paths/final_lock.json"))


def questions(part):
    if part=="dev":
        data={p.stem:read(p)["question"] for p in sorted(OLD.glob("*.json"))}
        assert len(data)==431
        return data
    assert part=="holdout" and read(HERE/"freeze.json")==fingerprint()
    rows=json.loads((HERE/"holdout.md").read_text().split(chr(96)*3+"json")[1].split(chr(96)*3)[0])
    assert len(rows)==len({x["qid"] for x in rows})==36
    return {x["qid"]:x["question"] for x in rows}


async def matched(http,part,arms):
    for arm in arms:
        async def one(k,q):
            req=engine.QueryRequest(question=q,top_k=5,use_graph=True,graph_strategies=engine.STRATEGIES,
                use_keyword_slot=True,fusion_alpha=.3,include_context=True,use_r3_evidence=True,
                use_local_kin=True,use_kin_witness=True,use_kin_semantics=True,use_kin_paths=True,
                use_kin_extract=arm=="candidate")
            assert req.use_kin_extract==(arm=="candidate")
            res=await engine.rag_query(req)
            assert res.sources and not res.retrieval_stats.strategy_errors and "生成回答時發生錯誤" not in res.answer
            row=dict(qid=k,question=q,calls=engine.CURRENT.get(),**res.model_dump(exclude_none=True))
            if arm=="base":
                return row
            prev=read((OLD if part=="dev" else OUT/"base")/(k+".json"))
            assert [s["id"] for s in row["sources"]]==[s["id"] for s in prev["sources"]],k
            audit=row["retrieval_stats"].get("grounding",{})
            calls=[]
            for token in row["calls"]:
                cached=read(OUT/"cache"/(token+".json"))
                if cached["params"]["messages"][0]["content"]==_INSTRUCTION:
                    assert "extraction" not in row
                    row["extraction"]=token
                    try:
                        result=json.loads(cached["answer"])
                    except (ValueError, TypeError):
                        result={}
                    if not isinstance(result,dict) or not isinstance(result.get("links"),list) or "task" not in result:
                        print(k, "invalid extraction", flush=True)
                        continue
                    print(k,result["task"],audit.get("method","decline"),len(result["links"]),
                          row["answer"].splitlines()[-1] if audit.get("method")=="extract" else "",flush=True)
                else:
                    calls.append(token)
            if audit.get("method")=="extract":
                assert "extraction" in row and calls==prev["calls"][:len(calls)],k
            else:
                assert prev["answer"]==row["answer"] and prev["calls"]==calls,k
            return row
        await run(http,part,[arm],replay_one=one)


if __name__=="__main__":
    part=sys.argv[1]
    assert part in ("dev","freeze","holdout")
    if part=="freeze":
        assert read(OUT/"candidate.json")["code"]==engine.version()
        assert len(list((OUT/"candidate").glob("*.json")))==431
        save(HERE/"freeze.json",fingerprint())
    else:
        engine.questions,engine.run,engine.OUT,engine.HERE=questions,matched,OUT,HERE
        asyncio.run(engine.main(part,["candidate"] if part=="dev" else ["base","candidate"]))
