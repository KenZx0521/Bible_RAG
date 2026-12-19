"""Independent run directory for the positional series revision. Reuse only model prompts."""
import asyncio
from pathlib import Path
import json
import sys
import replay_paths as first

engine, here, root = first.engine, first.HERE, first.ROOT
out = root / "series"
read,save = first.read,first.save


def fingerprint():
    sha=engine.collect.sha
    return dict(code=engine.version(), panel=sha(here/"transfer.md"), first=sha(here/"freeze.json"),
                plan=sha(here/"series_plan.md"), runner=sha(Path(__file__)), patch=sha(here/"series.patch"),
                original=sha(here/"replay_paths.py"), engine=sha(Path(engine.__file__)))


def questions(part):
    if part=="dev":
        paths=sorted((root/"candidate").glob("*.json"))
        assert len(paths)==407
        return {p.stem:read(p)["question"] for p in paths}
    assert part=="transfer" and read(here/"series_lock.json")==fingerprint()
    rows=json.loads((here/"transfer.md").read_text().split(chr(96)*3+"json")[1].split(chr(96)*3)[0])
    assert len(rows)==len({r["qid"] for r in rows})==24
    return {r["qid"]:r["question"] for r in rows}


async def compare(http,part,arms):
    if part=="transfer":
        await first.paired(http,part,arms)
        return

    async def one(k,q):
        req=engine.QueryRequest(question=q,top_k=5,use_graph=True,graph_strategies=engine.STRATEGIES,
            use_keyword_slot=True,fusion_alpha=.3,include_context=True,use_r3_evidence=True,
            use_local_kin=True,use_kin_witness=True,use_kin_semantics=True,use_kin_paths=True)
        res=await engine.rag_query(req)
        row=dict(qid=k,question=q,calls=engine.CURRENT.get(),**res.model_dump(exclude_none=True))
        assert res.sources and not res.retrieval_stats.strategy_errors
        a=read(root/"candidate"/(k+".json"))
        assert [s["id"] for s in a["sources"]]==[s["id"] for s in row["sources"]]
        if a["answer"]==row["answer"]:
            assert a["calls"]==row["calls"]
            if "event_choice" in a:
                row["event_choice"]=a["event_choice"]
        else:
            assert row["retrieval_stats"]["grounding"]["proof"]=="series"
            assert row["calls"]==a["calls"][:len(row["calls"])]
            print(k,row["answer"].splitlines()[-1],flush=True)
        return row
    await first.run(http,part,arms,replay_one=one)


if __name__=="__main__":
    part=sys.argv[1]
    assert part in ("dev","freeze","transfer")
    if part=="freeze":
        assert read(out/"candidate.json")["code"]==engine.version()
        assert len(list((out/"candidate").glob("*.json")))==407
        save(here/"series_lock.json",fingerprint())
    else:
        first.OUT=out
        engine.questions,engine.run,engine.OUT,engine.HERE=questions,compare,out,here
        asyncio.run(engine.main(part,["candidate"] if part=="dev" else ["base","candidate"]))
