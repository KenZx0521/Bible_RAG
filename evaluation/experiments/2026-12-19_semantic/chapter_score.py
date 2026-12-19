"""Recalculate the second revision separately from the frozen S comparison."""
from collections import Counter
import json
import sys

from chapter_review import revised
from review import HERE, OUT, prev, read, csvrows, sha, Verses
from score import paired, write


def grades():
    fence=chr(96)*3
    data = (HERE/"chapter_grades.md").read_text().split(fence+"tsv")[1].split(fence)[0].strip()
    marks = {}
    for line in data.splitlines():
        k,g,reason = line.split(maxsplit=2)
        assert k not in marks and len(k)==12 and g in {"1S","1E","1N","0S","0E","0N"} and reason
        marks[k]=(g,reason)
    return marks


def export():
    prior = {r["qid"]:r for r in csvrows(HERE/"results.csv") if r["arm"]=="new"}
    vote = grades()
    used=set()
    grid=Verses()
    rows=[]
    for k,item,(q,ref),a,b in revised():
        rgroup=k.startswith("R")
        changed=a["answer"]!=b["answer"]
        group="R" if rgroup else "F" if k.startswith("F") else "dev"
        if not rgroup:
            assert prior[k]["answer_sha"]==sha(a["answer"])
        assert a["question"]==b["question"]==q
        assert [r["id"] for r in a["sources"]]==[r["id"] for r in b["sources"]]
        if changed:
            assert b["retrieval_stats"]["route_used"]=="R2"
            assert b["retrieval_stats"]["grounding"]["method"]=="semantic"
            units=b["aux_card"]["evidence"]
            assert list(grid.find(b["answer"]))==units
            for u in units:
                assert "「"+" ".join(grid.text[u].split())+"」" in b["answer"]
        for arm,row in (("before",a),("chapter",b)):
            key=prev.code(k,row)
            if changed or rgroup:
                used.add(key)
                mark=vote[key][0]
            else:
                mark=prior[k]["grade"]
            for token in row["calls"]:
                c=read(OUT/"cache"/(token+".json"))
                assert sha(json.dumps([c["kind"],c["params"]],sort_keys=True))==token
                assert c.get("finish") in (None,"stop")
            rows.append(dict(qid=k,group=group,eligible=item["eligible"],kind=item.get("kind",""),
                cluster=item["group"] if group!="dev" else k.split("_")[0][:1]+"/"+item["cluster"],
                arm=arm,id=key,answer_sha=sha(row["answer"]),grade=mark,prior=prior[k]["grade"] if not rgroup else "",
                calls=len(row["calls"]),changed=int(changed),route=row["retrieval_stats"]["route_used"],
                method=row["retrieval_stats"].get("grounding",{}).get("method","generated"),
                proof="|".join(row["aux_card"]["evidence"]) if changed and arm=="chapter" else ""))
    assert used==vote.keys()
    write(HERE/"chapter_results.csv",rows)


def calculate():
    rows=csvrows(HERE/"chapter_results.csv")
    votes=grades()
    assert len({(r["qid"],r["arm"]) for r in rows})==len(rows)==646
    for r in rows:
        assert r["grade"]==(votes[r["id"]][0] if r["id"] in votes else r["prior"])
        r.update(right=int(r["grade"][0]),support=int(r["grade"]=="1S"))
    def counts(batch):
        return dict(n=len(batch),right=sum(r["right"] for r in batch),support=sum(r["support"] for r in batch),
            errors=sum(r["grade"][1]=="E" for r in batch),calls=sum(int(r["calls"]) for r in batch))
    report={}
    for group in ("dev","F","R"):
        items=[r for r in rows if r["group"]==group]
        for label,sub in [(group,items)]+[(group+"/"+x,[r for r in items if x in (r["kind"],r["eligible"])])
                                        for x in ("checked","neither","direct","paraphrase","control") if group!="dev"]:
            if not sub:
                continue
            a,b=({r["qid"]:r for r in sub if r["arm"]==arm} for arm in ("before","chapter"))
            report[label]=dict(before=counts(a.values()),chapter=counts(b.values()),
                delta=paired(b,a),changed=sorted(k for k in a if a[k]["id"]!=b[k]["id"]),
                gains=sorted(k for k in a if a[k]["right"]<b[k]["right"]),
                losses=sorted(k for k in a if a[k]["right"]>b[k]["right"]),
                regraded=sorted(k for k in a if a[k]["prior"] and a[k]["prior"]!=a[k]["grade"]))
    return report


if __name__=="__main__":
    if "--export" in sys.argv:
        export()
    result=calculate()
    if "--export" in sys.argv:
        (HERE/"chapter_report.json").write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n")
    assert result==read(HERE/"chapter_report.json")
    for g,v in result.items():
        print(g,v["before"],v["chapter"],v["gains"],v["losses"],v["regraded"])
