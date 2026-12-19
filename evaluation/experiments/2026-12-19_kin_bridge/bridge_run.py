"""Run old and new queries without passing IDs, keys, or evaluation metadata to the API."""
import asyncio
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent/"2026-12-19_grounding"))
import run as engine
from utils.kg import kin_bridge, kin_extract

OUT = Path(os.environ.get("BRIDGE_DIR","evaluation/results_kin_bridge_20261219"))
OLD = Path("evaluation/results_kin_extract_20261219/candidate")
read, save, run = engine.read, engine.save, engine.run


def fingerprint():
    sha = engine.collect.sha
    return dict(code=engine.version(), panel=sha(HERE/"holdout.md"), driver=sha(Path(__file__)),
                plan=sha(HERE/"plan.md"), engine=sha(Path(engine.__file__)),
                previous=sha(HERE.parent/"2026-12-19_kin_extract/freeze.json"))


def questions(part):
    if part == "dev":
        rows = {p.stem:read(p)["question"] for p in sorted(OLD.glob("*.json"))}
        assert len(rows) == 467
        return rows
    assert part=="holdout" and read(HERE/"freeze.json")==fingerprint()
    rows=json.loads((HERE/"holdout.md").read_text().split(chr(96)*3+"json")[1].split(chr(96)*3)[0])
    assert len(rows)==len({x["qid"] for x in rows})==36
    assert all(not (OLD/(r["qid"]+".json")).exists() for r in rows)
    return {r["qid"]:r["question"] for r in rows}


async def matched(http,part,arms):
    for arm in arms:
        async def one(k,q):
            req=engine.QueryRequest(question=q,top_k=5,use_graph=True,graph_strategies=engine.STRATEGIES,
                use_keyword_slot=True,fusion_alpha=.3,include_context=True,use_r3_evidence=True,
                use_local_kin=True,use_kin_witness=True,use_kin_semantics=True,use_kin_paths=True,
                use_kin_extract=True,use_kin_bridge=arm=="candidate")
            assert req.use_kin_bridge==(arm=="candidate")
            res=await engine.rag_query(req)
            assert res.sources and not res.retrieval_stats.strategy_errors and "生成回答時發生錯誤" not in res.answer
            row=dict(qid=k, question=q, calls=engine.CURRENT.get(), **res.model_dump(exclude_none=True))
            audit=row["retrieval_stats"].get("kin_extraction",{})
            method=row["retrieval_stats"].get("grounding",{}).get("method")
            for token in row["calls"]:
                cache=read(OUT/"cache"/(token+".json"))
                if cache["params"]["messages"][0]["content"] in (kin_bridge._INSTRUCTION,kin_extract._INSTRUCTION):
                    assert "extraction" not in row
                    row["extraction"]=token
            assert bool(audit.get("called"))==("extraction" in row)
            if arm=="base":
                return row
            prev=read((OLD if part=="dev" else OUT/"base")/(k+".json"))
            assert [s["id"] for s in row["sources"]]==[s["id"] for s in prev["sources"]],k
            was=prev["retrieval_stats"].get("grounding",{}).get("method")=="extract"
            now=method in ("direct","bridge")
            def core(doc):
                return [t for t in doc["calls"] if t!=doc.get("extraction")]
            before,after=core(prev),core(row)
            if now:
                assert after==before[:len(after)], k
            elif not was:
                assert after==before and row["answer"]==prev["answer"], k
            if now or was or "extraction" in row:
                print(k,audit.get("status"),method or "-",row["answer"].splitlines()[-1][:95] if now else "-",flush=True)
            return row
        await run(http,part,[arm],replay_one=one)


if __name__=="__main__":
    part=sys.argv[1]
    assert part in ("dev","freeze","holdout")
    if part=="freeze":
        assert read(OUT/"candidate.json")["code"]==engine.version()
        assert len(list((OUT/"candidate").glob("*.json")))==467
        save(HERE/"freeze.json",fingerprint())
    else:
        engine.questions,engine.run,engine.OUT,engine.HERE=questions,matched,OUT,HERE
        asyncio.run(engine.main(part,["candidate"] if part=="dev" else ["base","candidate"]))
