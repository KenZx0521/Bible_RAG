"""Independent revision for single-chapter eligibility. Do not reopen the S experiment."""
import asyncio
import json
from pathlib import Path
import replay

engine, here, out = replay.engine, replay.HERE, replay.OUT
read, save = engine.read, engine.save


def fingerprint():
    return dict(code=engine.version(), model_replay=engine.collect.sha(Path(replay.__file__)),
                runner=engine.collect.sha(Path(__file__)), patch=engine.collect.sha(here/"chapter.patch"),
                panel=engine.collect.sha(here/"chapter.md"))


def questions(part):
    if part=="chapter":
        assert fingerprint()==read(here/"chapter_lock.json")
        raw = (here/"chapter.md").read_text()
        rows = json.loads(raw.split(chr(96)*3+"json")[1].split(chr(96)*3)[0])
        assert len({r["qid"] for r in rows})==len(rows)
        return {r["qid"]:r["question"] for r in rows}
    items = {p.stem:read(p)["question"] for p in (out/"candidate").glob("*.json")
             if not p.stem.startswith(("S","R"))}
    assert len(items)==307
    return items


async def paired(http, part, arms):
    for arm in arms:
        async def one(k,q):
            req = engine.QueryRequest(question=q,top_k=5,use_graph=True,graph_strategies=engine.STRATEGIES,
                use_keyword_slot=True,fusion_alpha=.3,include_context=True,use_r3_evidence=True,
                use_local_kin=True,use_kin_witness=True,use_kin_semantics=arm=="chapter")
            response = await query(req)
            assert response.sources and not response.retrieval_stats.strategy_errors
            assert "生成回答時發生錯誤" not in response.answer
            row = dict(qid=k,question=q,calls=engine.CURRENT.get(),**response.model_dump(exclude_none=True))
            if arm=="original":
                return row
            prev = read(out/("original" if part=="chapter" else "candidate")/(k+".json"))
            assert [s["id"] for s in prev["sources"]]==[s["id"] for s in row["sources"]]
            stats=row["retrieval_stats"]
            assert stats["route_used"]==prev["retrieval_stats"]["route_used"]
            if row["answer"]!=prev["answer"]:
                if part!="chapter":
                    assert stats["route_used"]=="R2"
                assert stats["grounding"]["method"]=="semantic" and len(row["calls"])==1
                print(k,stats["route_used"],row["answer"].splitlines()[-1],flush=True)
            elif row["calls"]!=prev["calls"]:
                assert row["calls"][1:]==prev["calls"]
                choice=read(out/"cache"/(row["calls"][0]+".json"))
                assert json.loads(choice["answer"])["candidate"]!=1
            return row
        (out/arm).mkdir(exist_ok=True)
        await replay.run(http,part,[arm],replay_one=one)


if __name__=="__main__":
    import sys
    query=engine.rag_query
    part=sys.argv[1]
    assert part in ("regression","chapter")
    engine.questions,engine.OUT,engine.run,engine.HERE=questions,out,paired,here
    if part=="chapter":
        save(here/"chapter_lock.json",fingerprint())
    else:
        save(out/"regression.json",engine.version())
    async def run(http,p,arms):
        await paired(http,p,["original","chapter"] if p=="chapter" else ["chapter"])
    engine.run=run
    asyncio.run(engine.main(part,[]))
