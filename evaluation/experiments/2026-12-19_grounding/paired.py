"""Secondary comparison on the previous D1 inputs. Reuse the old checked/event path as-is."""
import asyncio
from pathlib import Path


import httpx

from blind import lines
from run import OUT, HERE, main, read, save, questions, version, CURRENT, STRATEGIES
from utils import grounding
from utils.kg import kin_calc
from serving import context

PRIOR = Path("evaluation/results_revision_20261219")


async def replay():
    from run import run
    assert read(OUT/"candidate.json")["code"] == version()
    plans = questions("dev")
    states = {}
    for evidence, response in ((Path("evaluation/results_kg_ablation_20261217/v3.jsonl"), PRIOR/"v3/answers.json"),
                               (PRIOR/"pilot/sources.jsonl", PRIOR/"pilot/extended.json")):
        pool = {r["qid"]:r["sources"] for r in lines(evidence)}
        for r in read(response):
            if r["arm"]=="D1":
                k = r["qid"]
                states[k] = (r, [pool[k][i] for i in r["sources"]])
    assert plans.keys()==states.keys()
    for name in ("D1","enhanced"):
        (OUT/name).mkdir(exist_ok=True)
    active = context.active()

    async def one(k,q):
        old,sources = states[k]
        original = dict(qid=k, question=q, answer=old["answer"], method=old["method"], ids=old["sources"])
        save(OUT/"D1"/(k+".json"), original)
        if old["method"]!="generated":
            return dict(**original, calls=[], added=[], preserved=True)
        stats = dict(graph_strategies=STRATEGIES)
        proof = await kin_calc.calculate(q, sources, stats, active)
        if proof and proof.skip_reason not in (None,"unverified"):
            raise RuntimeError((k,proof.skip_reason))
        choice = await grounding.prepare(q,sources,stats,proof if proof and proof.text else None,active,
                                          keyword=True,use_graph=True)
        if choice.card:
            text=choice.card.text
        else:
            text=await grounding.generate(q,choice.sources,old["card"]["full"] or None,choice.audit)
        assert text and "生成回答時發生錯誤" not in text
        return dict(qid=k, question=q, answer=text, ids=old["sources"], calls=CURRENT.get(),
                    preserved=False, **choice.audit)

    async with httpx.AsyncClient(timeout=300,trust_env=False) as http:
        await run(http,"dev",["enhanced"], replay_one=one)


if __name__=="__main__":
    asyncio.run(main("paired",[]))
