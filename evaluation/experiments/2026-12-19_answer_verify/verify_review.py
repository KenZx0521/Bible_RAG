"""Preserve the baseline by exact answer hash. Keep answer keys outside the query runner."""
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PREV = HERE.parent/"2026-12-19_kin_bridge"
sys.path.insert(0,str(PREV))
import bridge_review as prior
from bridge_review import csvrows, prev, read, sha, Verses, pack

OUT = Path("evaluation/results_answer_verify_20261219")


def pairs(part):
    if part=="dev":
        table = {r["qid"]:r for r in csvrows(PREV/"results.csv") if r["arm"]=="new"}
        assert len(table)==503
        for oldpart in ("dev","B"):
            for k,_,ref,_,a in prior.pairs(oldpart):
                b = read(OUT/"candidate"/(k+".json"))
                assert sha(a["answer"])==table[k]["answer_sha"] and prev.code(k,a)==table[k]["id"]
                assert a["question"]==b["question"]==ref[0]
                yield k,table[k],ref,a,b
        return
    assert part in ("A","D")
    panel,lock,count = ("holdout.md","freeze.json",36) if part=="A" else ("transfer.md","transfer_lock.json",12)
    raw = (HERE/panel).read_text()
    assert sha(raw)==read(HERE/lock)["panel"]
    rows=json.loads(raw.split(chr(96)*3+"json")[1].split(chr(96)*3)[0])
    assert len(rows)==count
    for item in rows:
        k=item["qid"]
        a,b=[read(OUT/arm/(k+".json")) for arm in ("base","candidate")]
        assert a["question"]==b["question"]==item["question"]
        yield k,dict(item,cluster=item["group"]),(item["question"],item["answer"]+" "+" ".join(item["units"])),a,b


if __name__=="__main__":
    pack(sys.argv[1],pairs,OUT)
