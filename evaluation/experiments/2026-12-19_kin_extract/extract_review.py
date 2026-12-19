"""Reconstruct question / answer pairs for independent reading, outside model serving."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PREV = HERE.parent/"2026-12-19_kin_paths"
sys.path.insert(0,str(PREV))
from path_review import matched, prev, read, sha, csvrows, Verses, pack
from series_review import revision, ROOT

OUT = Path("evaluation/results_kin_extract_20261219")


def pairs(part):
    if part=="dev":
        table = {r["qid"]:r for r in csvrows(PREV/"final/results.csv") if r["arm"]=="new"}
        for group in (matched("dev"), matched("N"), revision("J")):
            for k,_,ref,_,_ in group:
                a,b = read(ROOT/"final"/(k+".json")),read(OUT/"candidate"/(k+".json"))
                assert sha(a["answer"])==table[k]["answer_sha"] and prev.code(k,a)==table[k]["id"]
                assert a["question"]==b["question"]==ref[0]
                yield k,table[k],ref,a,b
    else:
        assert part=="Q"
        raw=(HERE/"holdout.md").read_text()
        assert sha(raw)==read(HERE/"freeze.json")["panel"]
        rows=json.loads(raw.split(chr(96)*3+"json")[1].split(chr(96)*3)[0])
        assert len(rows)==36
        for r in rows:
            k=r["qid"]
            a,b=[read(OUT/arm/(k+".json")) for arm in ("base","candidate")]
            assert a["question"]==b["question"]==r["question"]
            yield k,dict(r,cluster=r["group"]),(r["question"],r["answer"]+" "+" ".join(r["units"])),a,b


if __name__=="__main__":
    pack(sys.argv[1],pairs,OUT)
