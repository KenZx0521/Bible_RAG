"""Paired backend replay, with independent D1 replay on the original D1 pool."""
import asyncio
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "2026-12-19_grounding"))
import run as engine
from blind import lines
from utils.kg import kin_witness

OUT = Path(os.environ.get("WITNESS_DIR", "evaluation/results_witness_20261219"))
OLD = engine.OUT
read, save = engine.read, engine.save
HOLDOUT = "4d1d9ff1cf8efd0e1b40353d782d54a5d62ef9bd3abcaebf4f2fb4231bbafe04"
original_run = engine.run


def questions(part):
    if part == "dev":
        rows = [read(p) for p in sorted((OLD / "local").glob("*.json"))]
        rows += [read(p) for p in sorted((OLD / "base").glob("H*.json"))]
        assert len(rows) == 223
    else:
        lock = read(HERE / "freeze.json")
        assert lock == fingerprint()
        s = (HERE / "holdout.md").read_text()
        assert engine.digest(s) == HOLDOUT
        rows = json.loads(s.split(chr(96)*3 + "json")[1].split(chr(96)*3)[0])
        assert len(rows) == len({r["qid"] for r in rows}) == 42
    return {r["qid"]:r["question"] for r in rows}


def fingerprint():
    return dict(code=engine.version(), holdout=HOLDOUT, plan=engine.collect.sha(HERE / "plan.md"),
                replay=engine.collect.sha(Path(__file__)), engine=engine.collect.sha(Path(engine.__file__)))


async def research():
    dest = OUT / "D1"
    dest.mkdir(exist_ok=True)
    for path in [Path("evaluation/results_kg_ablation_20261217/v3.jsonl"),
                 Path("evaluation/results_revision_20261219/pilot/sources.jsonl")]:
        for batch in lines(path):
            k = batch["qid"]
            row = read(OLD / "D1local" / (k + ".json"))
            if row["method"] == "generated":
                sources = [batch["sources"][i] for i in row["ids"]]
                got = await kin_witness.prove(row["question"], sources, engine.context.active(), allow_regnal=True)
                if got:
                    row.update(method="witness", proof=got[0], answer=got[1].text, calls=[])
                    print("D1", k, got[0], got[1].text.splitlines()[-1], flush=True)
            save(dest / (k + ".json"), row)
    assert len(list(dest.glob("*.json"))) == 188


async def paired(http, part, arms):
    for name in arms:
        async def one(k, q):
            req = engine.QueryRequest(question=q, top_k=5, use_graph=True, graph_strategies=engine.STRATEGIES,
                    use_keyword_slot=True, fusion_alpha=.3, include_context=True, use_r3_evidence=True,
                    use_local_kin=True, use_kin_witness=name != "base")
            result = await engine.rag_query(req)
            stats = result.retrieval_stats
            assert result.sources and not stats.strategy_errors and "生成回答時發生錯誤" not in result.answer, k
            row = dict(qid=k, question=q, calls=engine.CURRENT.get(), **result.model_dump(exclude_none=True))
            audit = row["retrieval_stats"].get("grounding", {})
            if name != "base":
                ref = OLD / ("base" if k.startswith("H") else "local") if part == "dev" else OUT / "base"
                prev = read(ref / (k + ".json"))
                assert [s["id"] for s in row["sources"]] == [s["id"] for s in prev["sources"]], k
                if audit.get("method") != "witness":
                    assert prev["calls"] == row["calls"] and prev["answer"] == row["answer"], k
                else:
                    assert not row["calls"], k
                    print(k, audit["proof"], row["answer"].splitlines()[-1], flush=True)
            return row
        await original_run(http, part, [name], replay_one=one)
    if part == "dev":
        await research()


if __name__ == "__main__":
    part = sys.argv[1]
    assert part in ("dev", "holdout", "freeze")
    if part == "freeze":
        save(HERE / "freeze.json", fingerprint())
    else:
        engine.questions, engine.run, engine.OUT, engine.HERE = questions, paired, OUT, HERE
        asyncio.run(engine.main(part, ["local"] if part == "dev" else ["base", "candidate"]))
