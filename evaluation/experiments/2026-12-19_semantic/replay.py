"""Paired replay through rag_query with prior prompt cache and one bounded semantic selection."""
import asyncio
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "2026-12-19_grounding"))
import run as engine
from utils.kg import kin_semantic

OLD = Path("evaluation/results_witness_20261219")
OUT = Path(os.environ.get("SEMANTIC_DIR", "evaluation/results_semantic_20261219"))
read, save = engine.read, engine.save
run = engine.run


def fingerprint():
    return dict(code=engine.version(), holdout=engine.collect.sha(HERE/"holdout.md"),
                replay=engine.collect.sha(Path(__file__)), plan=engine.collect.sha(HERE/"plan.md"),
                engine=engine.collect.sha(Path(engine.__file__)))


def questions(part):
    if part == "dev":
        paths = list((OLD/"local").glob("*.json")) + list((OLD/"candidate").glob("*.json"))
        assert len(paths)==283
        return {p.stem:read(p)["question"] for p in sorted(paths)}
    assert read(HERE/"freeze.json") == fingerprint()
    s = (HERE/"holdout.md").read_text()
    rows = json.loads(s.split(chr(96)*3 + "json")[1].split(chr(96)*3)[0])
    assert len({r["qid"] for r in rows}) == len(rows)
    return {r["qid"]:r["question"] for r in rows}


async def paired(http, part, arms):
    for arm in arms:
        async def one(k, q):
            req = engine.QueryRequest(question=q, top_k=5, use_graph=True, graph_strategies=engine.STRATEGIES,
                use_keyword_slot=True, fusion_alpha=.3, include_context=True, use_r3_evidence=True,
                use_local_kin=True, use_kin_witness=True, use_kin_semantics=arm=="candidate")
            response = await engine.rag_query(req)
            assert response.sources and not response.retrieval_stats.strategy_errors, k
            assert "生成回答時發生錯誤" not in response.answer, k
            row = dict(qid=k, question=q, calls=engine.CURRENT.get(), **response.model_dump(exclude_none=True))
            if arm=="base":
                return row
            folder = OLD/("candidate" if k.startswith(("W","T")) else "local") if part=="dev" else OUT/"base"
            prev = read(folder/(k+".json"))
            assert [r["id"] for r in row["sources"]]==[r["id"] for r in prev["sources"]], k
            audit = row["retrieval_stats"].get("grounding",{})
            calls = row["calls"][:]
            selected = audit.get("method") == "semantic"
            row["selection"] = "skip"
            if calls:
                first = read(OUT/"cache"/(calls[0]+".json"))
                if first["params"]["messages"][0]["content"]==kin_semantic._INSTRUCTION:
                    calls.pop(0)
                    choice = json.loads(first["answer"])["candidate"]
                    assert type(choice) is int
                    row["selection"] = "accept" if selected else "decline"
                    print(k,row["selection"],audit.get("proof"),choice,
                          row["answer"].splitlines()[-1][:90] if selected else "",flush=True)
            if not selected:
                assert prev["answer"]==row["answer"] and calls==prev["calls"], k
            else:
                assert row["selection"]=="accept" and not calls, k
            return row
        await run(http, part, [arm], replay_one=one)


if __name__=="__main__":
    part = sys.argv[1]
    assert part in ("dev","freeze","holdout")
    if part=="freeze":
        assert read(OUT/"candidate.json")["code"]==engine.version()
        save(HERE/"freeze.json",fingerprint())
    else:
        engine.questions,engine.run,engine.OUT,engine.HERE = questions,paired,OUT,HERE
        asyncio.run(engine.main(part, ["candidate"] if part=="dev" else ["base","candidate"]))
