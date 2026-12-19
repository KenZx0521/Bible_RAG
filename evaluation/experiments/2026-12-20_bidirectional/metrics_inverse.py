"""Compare complete answers, cited evidence, and the two perspectives of each reserved family."""
from collections import Counter
import json
import sys
import re

from review_inverse import HERE, OUT, PREV, prev, pairs, read, csvrows, sha, Verses
from metrics import votes, metadata
from score import paired, write


def audit(k, a, b, grid):
    assert [(x["id"],x.get("context")) for x in a["sources"]]==[(x["id"],x.get("context")) for x in b["sources"]], k
    assert metadata(a)==metadata(b) and a["calls"]==b["calls"], k
    for part in ("answer_roles","answer_verification","answer_parts","semantic_plan"):
        assert a["retrieval_stats"].get(part)==b["retrieval_stats"].get(part), k
    for c in set(b["calls"]):
        cached=read(OUT/"cache"/(c+".json"))
        assert c==sha(json.dumps([cached["kind"],cached["params"]],sort_keys=True))
        assert cached.get("finish") in (None,"stop")
    trace = b["retrieval_stats"].get("bidirectional_kin", {})
    assert not a["retrieval_stats"].get("bidirectional_kin")
    assert trace.get("draft_sha",sha(b["answer"]))==sha(a["answer"]), k
    changed = a["answer"] != b["answer"]
    assert changed == (trace.get("status")=="corrected")
    if not trace.get("path"):
        assert not changed
        return [], []
    assert trace["status"] in ("kept","corrected")
    units = trace["units"]
    path, citations = [], []
    current = trace["subject"]
    for pos, edge in enumerate(trace["path"],1):
        assert edge["source"] == current
        current = edge["target"]
        assert {edge["unit"],edge["role_unit"],*edge["context"]} <= set(units)
        path.append(dict(qid=k,ordinal=pos,source=edge["source"],target=current,kind=edge["kind"],
                         unit=edge["unit"],role_unit=edge["role_unit"],context="|".join(edge["context"])))
    assert current == trace["target"]
    if changed:
        assert trace["conclusion"] in b["answer"]
        refs = grid.find(b["answer"])
        for u in units:
            key = u.split("-")[0]
            text = " ".join(grid.text[key].split())
            assert any(text in " ".join(s["context"].split()) and s["start_key"].split(".")[0]==key.split(".")[0]
                       for s in a["sources"]), (k,u)
            assert key in refs,(k,u,refs)
            citations.append(dict(qid=k, unit=u, verse_sha=sha(text)))
    return path, citations


def export():
    grid=Verses()
    decisions=votes(HERE)
    rows,links,citations,coverage=[],[],[],[]
    used=set()
    def plain(s):
        return re.sub("[^一-鿿0-9]","",s)
    for part in ("dev","I","IX"):
        for k,item,_,a,b in pairs(part):
            path, units = audit(k,a,b,grid)
            links.extend(path)
            citations.extend(units)
            if part!="dev":
                missing=[u for u in item["units"] if not any(plain(grid.text[u.split("-")[0]]) in plain(s["context"])
                           for s in b["sources"] if s["start_key"].split(".")[0]==u.split(".")[0])]
                coverage.append(dict(qid=k, panel=part, count=len(item["units"]),hits=len(item["units"])-len(missing),
                                     missing="|".join(missing)))
            for arm,row in (("old",a),("new",b)):
                uid=prev.code(k,row)
                if uid in decisions:
                    used.add(uid)
                if part=="dev" and uid==item["id"]:
                    grade=item["grade"]
                    if uid in decisions and grade!=decisions[uid][0]:
                        print("Retaining original grade",k,grade,decisions[uid])
                else:
                    grade=decisions[uid][0]
                method,proof,route=metadata(row)
                info=row["retrieval_stats"].get("bidirectional_kin",{})
                rows.append(dict(qid=k,panel=part,group=item["group"] if part=="dev" else part,
                    cluster=item["cluster"],eligible=item["eligible"],arm=arm,id=uid,
                    answer_sha=sha(row["answer"]),grade=grade,calls=len(row["calls"]),method=method,
                    proof=proof,route=route,status=info.get("status","bypass"),subject=info.get("subject",""),
                    target=info.get("target",""),title=info.get("title",""),hops=len(info.get("path",[])),
                    units="|".join(info.get("units",[]))))
    assert used==decisions.keys()
    for name, data in (("results", rows),("links",links),("citations",citations),("coverage",coverage)):
        write(HERE/(name+".csv"),data)


def compare(rows):
    a,b=[{r["qid"]:dict(r,right=int(r["grade"][0]),both=int(r["grade"]=="1S"))
          for r in rows if r["arm"]==arm} for arm in ("old","new")]
    assert len(a)==len(b)==len(rows)//2
    changed=sorted(k for k in b if a[k]["answer_sha"]!=b[k]["answer_sha"])
    for k in b:
        assert all(a[k][c]==b[k][c] for c in ("calls","cluster","eligible","method","route","proof"))
        assert (k in changed)==(b[k]["status"]=="corrected")
        if k not in changed:
            assert a[k]["grade"]==b[k]["grade"]
    def counts(items):
        values=list(items.values())
        return dict(right=sum(r["right"] for r in values),supported=sum(r["both"] for r in values),
                    calls=sum(int(r["calls"]) for r in values),
                    **{c:sum(r["grade"][1]==c for r in values) for c in "SEN"})
    return dict(old=counts(a),new=counts(b),right=paired(b,a),supported=paired(b,a,"both"),
                changed=changed,incorrect=[k for k in changed if not b[k]["right"]],
                flow=dict(Counter(r["status"] for r in b.values())),
                gained=[k for k in changed if b[k]["right"]>a[k]["right"]],
                lost=[k for k in changed if b[k]["right"]<a[k]["right"]],
                supported_gained=[k for k in changed if b[k]["both"]>a[k]["both"]],
                supported_lost=[k for k in changed if b[k]["both"]<a[k]["both"]])


def bidirectional(rows):
    groups=sorted({r["cluster"] for r in rows})
    assert len(groups)==12
    table=[]
    by_arm={"old":{}, "new":{}}
    for g in groups:
        item=dict(cluster=g)
        for arm, scores in by_arm.items():
            subset={r["eligible"]:r for r in rows if r["cluster"]==g and r["arm"]==arm}
            f,r=subset["forward"],subset["reverse"]
            for row in (f,r):
                label=row["eligible"]
                item[label]=row["qid"]
                item[arm+"_"+label]=row["grade"]
                if arm=="new":
                    item[label+"_status"]=row["status"]
                    item[label+"_title"]=row["title"]
            scores[g]=dict(cluster=g,right=int(f["grade"][0]==r["grade"][0]=="1"),
                           both=int(f["grade"]==r["grade"]=="1S"))
            if arm=="new":
                item["opposite"]=int(bool(f["subject"]) and (f["subject"],f["target"])==(r["target"],r["subject"]))
                item["proved_pair"]=int(item["opposite"] and bool(f["units"] and r["units"]))
        table.append(item)
    old,new=by_arm.values()
    summary=dict(right=paired(new,old),supported=paired(new,old,"both"),
                 opposite=sum(r["opposite"] for r in table),proved_pair=sum(r["proved_pair"] for r in table))
    for arm,scores in by_arm.items():
        summary[arm]=dict(right=sum(x["right"] for x in scores.values()),supported=sum(x["both"] for x in scores.values()))
    return table,summary


def verify():
    rows=csvrows(HERE/"results.csv")
    assert len(rows)==len({(r["qid"],r["arm"]) for r in rows})==2*(685+36+24)
    decisions=votes(HERE)
    base={r["qid"]:r for r in csvrows(PREV/"results.csv") if r["arm"]=="new"}
    for r in rows:
        k=r["qid"]
        if r["panel"]=="dev":
            assert r["cluster"]==base[k]["cluster"] and r["group"]==base[k]["group"]
        if r["panel"]=="dev" and (r["arm"]=="old" or r["id"]==base[k]["id"]):
            assert all(r[c]==base[k][c] for c in ("id","answer_sha","grade","eligible","calls"))
        else:
            assert r["grade"]==decisions[r["id"]][0]
    report={}
    paired_rows=[]
    for panel, n in (("dev",685),("I",36),("IX",24)):
        sub=[r for r in rows if r["panel"]==panel]
        assert len(sub)==2*n
        field="group" if panel=="dev" else "eligible"
        report[panel]={"all":compare(sub)}
        for label in sorted({r[field] for r in sub}):
            report[panel][label]=compare([r for r in sub if r[field]==label])
        if panel!="dev":
            items,report[panel]["pairs"]=bidirectional(sub)
            paired_rows.extend(items)
    index={r["qid"]:r for r in rows if r["arm"]=="new"}
    links=csvrows(HERE/"links.csv")
    assert Counter(x["qid"] for x in links)==Counter({k:int(r["hops"]) for k,r in index.items() if r["units"]})
    for k,r in index.items():
        if not r["units"]:
            assert r["status"] not in ("corrected","kept")
            continue
        current=r["subject"]
        for x in (z for z in links if z["qid"]==k):
            assert current==x["source"]
            assert {x["unit"],x["role_unit"]}.issubset(r["units"].split("|"))
            current=x["target"]
        assert current==r["target"] and r["title"]
    assert Counter((x["qid"],x["unit"]) for x in csvrows(HERE/"citations.csv"))==Counter(
        (k,u) for k,r in index.items() if r["status"]=="corrected" for u in r["units"].split("|"))
    coverage=csvrows(HERE/"coverage.csv")
    assert len(coverage)==60 and {r["qid"] for r in coverage}=={k for k,r in index.items() if r["panel"]!="dev"}
    for r in coverage:
        assert r["panel"]==index[r["qid"]]["panel"]
        assert int(r["count"])-int(r["hits"])==len(list(filter(None,r["missing"].split("|"))))
    return report,paired_rows


if __name__=="__main__":
    if "--export" in sys.argv:
        export()
    report,paired_rows=verify()
    if "--export" in sys.argv:
        (HERE/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
        write(HERE/"pairs.csv",paired_rows)
    assert report==read(HERE/"report.json")
    assert csvrows(HERE/"pairs.csv")==[{k:str(v) for k,v in r.items()} for r in paired_rows]
    for p,value in report.items():
        print(p,value["all"],value.get("pairs",""))
