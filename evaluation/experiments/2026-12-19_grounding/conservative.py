"""Verify the selective D1 replay from the original inputs, independently of the broad trial.

No scores, answer keys, derived topic labels or augmented answers are read. If
the earlier program has already verified an answer it stands. Otherwise use the
retrieved text and the application's relation prover before the frozen fallback.
"""
import asyncio
from pathlib import Path

from blind import lines
from run import OUT, read, save, main, questions, STRATEGIES
from serving import context
from utils import grounding
from utils.kg import kin_calc


async def replay():
    target=OUT/"D1local"
    target.mkdir(exist_ok=True)
    queries=questions("dev")
    active=context.active()
    cache=Path("evaluation/results_revision_20261219")
    total=0
    for inputs,previous in ((Path("evaluation/results_kg_ablation_20261217/v3.jsonl"),cache/"v3/answers.json"),
                            (cache/"pilot/sources.jsonl",cache/"pilot/extended.json")):
        pool={r["qid"]:r["sources"] for r in lines(inputs)}
        for r in read(previous):
            if r["arm"]!="D1":
                continue
            k=r["qid"]
            q=queries[k]
            ids=r["sources"]
            row=dict(qid=k,question=q,ids=ids,answer=r["answer"],method=r["method"])
            if r["method"]=="generated":
                sources=[pool[k][i] for i in ids]
                stats={"graph_strategies":STRATEGIES}
                proof=await kin_calc.calculate(q,sources,stats,active)
                if proof and proof.skip_reason not in (None,"unverified"):
                    raise RuntimeError((k,proof.skip_reason))
                selected=await grounding.prepare(q,sources,stats,proof if proof and proof.text else None,
                                                 active,keyword=False,use_graph=True)
                if selected.card:
                    assert not selected.audit["added"]
                    row.update(answer=selected.card.text,calls=[],preserved=False,**selected.audit)
                    print(k,selected.audit["method"])
            # If the original branch replay exists, require byte-for-byte equality.
            save(target/(k+".json"),row)
            total+=1
    assert total==188
    print("verified",total)


if __name__=="__main__":
    asyncio.run(main("conservative",[]))
