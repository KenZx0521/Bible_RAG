"""Run matched requests against a single staging build, without passing labels to the backend."""
import asyncio
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "2026-12-19_grounding"))
import run as engine

OLD = Path("evaluation/results_semantic_20261219")
ROOT = Path("evaluation/results_kin_paths_20261219")
OUT = Path(os.environ.get("PATHS_DIR", ROOT))
read, save, run = engine.read, engine.save, engine.run


def fingerprint():
    return dict(code=engine.version(), holdout=engine.collect.sha(HERE/"holdout.md"),
                replay=engine.collect.sha(Path(__file__)), plan=engine.collect.sha(HERE/"plan.md"),
                engine=engine.collect.sha(Path(engine.__file__)))


def questions(part):
    if part == "refresh":
        paths = sorted((OLD/"candidate").glob("S*.json"))
        assert len(paths) == 42
    elif part == "dev":
        paths = sorted((OLD/"final").glob("*.json")) + sorted((ROOT/"base").glob("S*.json"))
        assert len({p.stem for p in paths}) == len(paths) == 365
    else:
        assert part == "holdout" and read(HERE/"freeze.json") == fingerprint()
        s = (HERE/"holdout.md").read_text()
        rows = json.loads(s.split(chr(96)*3 + "json")[1].split(chr(96)*3)[0])
        assert len({r["qid"] for r in rows}) == len(rows)
        return {r["qid"]:r["question"] for r in rows}
    return {p.stem:read(p)["question"] for p in paths}


async def paired(http, part, arms):
    for arm in arms:
        async def one(k, q):
            req = engine.QueryRequest(question=q, top_k=5, use_graph=True, graph_strategies=engine.STRATEGIES,
                use_keyword_slot=True, fusion_alpha=.3, include_context=True, use_r3_evidence=True,
                use_local_kin=True, use_kin_witness=True, use_kin_semantics=True,
                **({"use_kin_paths": True} if arm=="candidate" else {}))
            if arm == "candidate":
                assert req.use_kin_paths
            response = await engine.rag_query(req)
            assert response.sources and not response.retrieval_stats.strategy_errors, k
            assert "生成回答時發生錯誤" not in response.answer, k
            row = dict(qid=k, question=q, calls=engine.CURRENT.get(), **response.model_dump(exclude_none=True))
            if arm == "base":
                return row
            folder = (ROOT/"base" if k.startswith("S") else OLD/"final") if part=="dev" else OUT/"base"
            prev = read(folder/(k+".json"))
            assert [r["id"] for r in row["sources"]]==[r["id"] for r in prev["sources"]], k
            audit = row["retrieval_stats"].get("grounding",{})
            calls = []
            for token in row["calls"]:
                cached = read(OUT/"cache"/(token+".json"))
                prompt = cached["params"]["messages"][-1]["content"]
                if cached["kind"] == "read_or_order" and '"核對": "逐一確認' in prompt:
                    assert type(json.loads(cached["answer"])["candidate"]) is int
                    row["event_choice"] = token
                else:
                    calls.append(token)
            if audit.get("method") != "paths":
                assert prev["answer"]==row["answer"] and calls==prev["calls"], k
            else:
                assert calls == prev["calls"][:len(calls)], k
                print(k, audit.get("proof"), row["answer"].splitlines()[-1], flush=True)
            return row
        await run(http, part, [arm], replay_one=one)


if __name__=="__main__":
    part = sys.argv[1]
    assert part in ("refresh","dev","freeze","holdout")
    if part=="freeze":
        assert read(OUT/"candidate.json")["code"]==engine.version()
        save(HERE/"freeze.json",fingerprint())
    else:
        if part=="refresh":
            assert engine.version()==read(HERE.parent/"2026-12-19_semantic/final_lock.json")["code"]
            save(ROOT/"old_version.json",engine.version())
        engine.questions,engine.run,engine.OUT,engine.HERE = questions,paired,OUT,HERE
        asyncio.run(engine.main(part, {"dev":["candidate"],"refresh":["base"],"holdout":["base","candidate"]}[part]))
