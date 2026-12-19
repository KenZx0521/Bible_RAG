"""Rebuild the post-hoc direct-only arm with no rescoring of identical answer texts."""
import json
import sys

from bridge_metrics import HERE, OUT, read, csvrows, write, counts, paired


def export():
    data = []
    for row in csvrows(HERE/"results.csv"):
        if row["arm"]!="new":
            continue
        key = row["qid"]
        sample = read(OUT/"program"/(key+".json"))
        assert sample["qid"]==key
        data.append(dict(qid=key,panel=row["panel"],answer_sha=sample["answer_sha"],calls=len(sample["calls"])))
    write(HERE/"program.csv",data)


def scored(r):
    return dict(r,right=int(r["grade"][0]),both=int(r["grade"]=="1S"))


def verify():
    rows=csvrows(HERE/"results.csv")
    aux=csvrows(HERE/"program.csv")
    assert len(rows)==1006 and len(aux)==503
    report={}
    for part, n in (("dev",467),("B",36)):
        base,full=[{r["qid"]:scored(r) for r in rows if r["panel"]==part and r["arm"]==a}
                   for a in ("old","new")]
        arm = {}
        for r in aux:
            if r["panel"]!=part:
                continue
            k=r["qid"]
            ref=base[k] if full[k]["method"]=="bridge" else full[k]
            assert r["answer_sha"]==ref["answer_sha"]
            assert int(r["calls"])==int(ref["calls"])-int(ref["attempted"])
            arm[k]=dict(ref,calls=r["calls"])
        assert len(arm)==len(full)==len(base)==n
        report[part]=dict(program=counts(arm),program_vs_base=paired(arm,base),full_vs_program=paired(full,arm),
                          changed=sorted(k for k in full if full[k]["answer_sha"]!=arm[k]["answer_sha"]))
        print(part,report[part])
    return report


if __name__=="__main__":
    if "--export" in sys.argv:
        export()
    result=verify()
    if "--export" in sys.argv:
        (HERE/"program.json").write_text(json.dumps(result,indent=2)+"\n")
    assert read(HERE/"program.json")==result
