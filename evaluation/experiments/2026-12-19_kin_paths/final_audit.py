"""Audit the final revision with strict quotation boundaries on all path answers."""
from path_review import HERE, prev, read, csvrows, Verses, sha
from series_review import ROOT
from path_metrics import audit
from metrics import votes
from score import write

DEST=HERE/"final"


if __name__=="__main__":
    prior=csvrows(HERE/"series/results.csv")
    marks=votes(DEST)
    changes=[]
    citations=[]
    grid=Verses()
    ledger=[]
    for r in prior:
        if r["arm"]=="new":
            k=r["qid"]
            row=read(ROOT/"final"/(k+".json"))
            original=read(ROOT/"candidate"/(k+".json"))
            assert original["question"]==row["question"] and original["calls"]==row["calls"]
            assert [s["id"] for s in original["sources"]]==[s["id"] for s in row["sources"]]
            assert r["id"]==prev.code(k,original) and r["answer_sha"]==sha(original["answer"])
            assert original["retrieval_stats"].get("grounding")==row["retrieval_stats"].get("grounding")
            if original["answer"]!=row["answer"]:
                uid=prev.code(k,row)
                assert r["grade"]==marks[uid][0]
                changes.append(uid)
                r=dict(r,id=uid,answer_sha=sha(row["answer"]))
            if r["method"]=="paths":
                # All path activations in this replay were on dev and N.
                from path_review import OUT, OLD
                source=OUT/"base" if k[0] in "NS" else ROOT/"base" if k[0]=="J" else OLD/"final"
                citations.extend(audit(k,read(source/(k+".json")),row,grid,ROOT))
        ledger.append(r)
    assert set(changes)==marks.keys()
    assert all(r["exact"] for r in citations) and len(ledger)==862
    write(DEST/"results.csv",ledger)
    write(DEST/"citations.csv",citations)
    print("Changed",len(changes),"verified",len(citations),"citations",sum(r["edges"] for r in citations),"edges")
