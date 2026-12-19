"""Verify private answers, then publish only IDs, hashes, grades and proof statistics."""
from collections import Counter
import json
import re
import sys

from bridge_review import HERE, OUT, PREV, prev, pairs, read, csvrows, sha, Verses
from metrics import votes, metadata
from score import paired, write


def audit(k, a, b, grid):
    assert [x["id"] for x in a["sources"]]==[x["id"] for x in b["sources"]]
    method, _, _ = metadata(b)
    chosen = method in ("direct","bridge")
    info = b["retrieval_stats"].get("kin_extraction",{})
    assert chosen == (info.get("status")=="verified"), k
    if chosen:
        assert info["method"]==method and info["called"]==(method=="bridge")
    else:
        assert a["answer"]==b["answer"], k
    assert bool(info.get("called"))==("extraction" in b), (k,info)
    assert info.get("status")!="unavailable"
    calls=[c for c in b["calls"] if c!=b.get("extraction")]
    prev_calls=[c for c in a["calls"] if c!=a.get("extraction")]
    assert calls==(prev_calls[:len(calls)] if chosen else prev_calls), k
    for c in set(a["calls"]+b["calls"]):
        cached=read(OUT/"cache"/(c+".json"))
        assert c==sha(json.dumps([cached["kind"],cached["params"]],sort_keys=True))
        assert cached.get("finish") in (None,"stop"),(k,c,cached.get("finish"))
    if not chosen:
        return []
    ground=b["retrieval_stats"]["grounding"]
    edges=ground["edges"]
    units=b["aux_card"]["evidence"]
    assert set(units)=={u for edge in edges for u in edge["units"]}
    assert ground["inferred_links"]==sum(not e["extracted"] for e in edges)
    for e in edges:
        evidence=" ".join(grid.text[u.split("-")[0]] for u in e["units"])
        assert e["source"] in evidence and e["target"] in evidence, (k,e)
    if method=="bridge":
        cached=read(OUT/"cache"/(b["extraction"]+".json"))
        source=dict(json.loads(cached["params"]["messages"][-1]["content"])["原文"])
        proposal=json.loads(cached["answer"])["links"]
        assert any(e["extracted"] for e in edges)
        for e in edges:
            if e["extracted"]:
                assert any((x["parent"],x["child"])==(e["source"],e["target"])
                           and any(source[x["verse"]]==grid.text[u.split("-")[0]] for u in e["units"])
                           for x in proposal), (k,e)
    blocks=re.findall(r"「(.*?)」【([^】]+)】",b["answer"])
    assert len(blocks)==len(units)
    citations=[]
    for unit,(quote,label) in zip(units,blocks):
        key=unit.split("-")[0]
        text=" ".join(grid.text[key].split())
        assert quote==text and list(grid.find(label))[0]==key and label.endswith(":"+unit.rsplit(".",1)[1]),(k,unit)
        assert any(text in " ".join(s["context"].split()) for s in a["sources"])
        # Attribute multi-verse links to the last unit once. Preserve all supporting units.
        steps=[e for e in edges if unit==e["units"][-1]]
        citations.append(dict(qid=k,method=method,unit=unit,verse_sha=sha(text),edges=len(steps),
                              extracted=sum(e["extracted"] for e in steps)))
    return citations


def export():
    grid=Verses()
    decisions=votes(HERE)
    rows,citations=[],[]
    used=set()
    for part in ("dev","B"):
        for k,item,_,a,b in pairs(part):
            citations.extend(audit(k,a,b,grid))
            for arm,row in (("old",a),("new",b)):
                uid=prev.code(k,row)
                if uid in decisions:
                    used.add(uid)
                if part=="dev" and uid==item["id"]:
                    grade=item["grade"]
                    if uid in decisions and grade!=decisions[uid][0]:
                        print("Original grade retained",k,grade,decisions[uid])
                else:
                    grade=decisions[uid][0]
                method,kind,route=metadata(row)
                trace=row["retrieval_stats"].get("kin_extraction",{})
                rows.append(dict(qid=k,panel=part,group="V3" if k.startswith("V3") else k[0],
                    cluster=item["cluster"],eligible=item["eligible"],kind=item.get("kind",""),arm=arm,id=uid,
                    answer_sha=sha(row["answer"]),grade=grade,calls=len(row["calls"]),method=method,
                    proof=kind,route=route,status=trace.get("status","prior_or_route"),
                    attempted=int(trace.get("called",False)),proposals=trace.get("links",0)))
    assert used==decisions.keys(),used.symmetric_difference(decisions)
    write(HERE/"results.csv",rows)
    write(HERE/"citations.csv",citations)


def counts(rows):
    values=list(rows.values())
    return dict(right=sum(r["right"] for r in values),supported=sum(r["both"] for r in values),
                calls=sum(int(r["calls"]) for r in values),**{
                    c:sum(r["grade"][1]==c for r in values) for c in "SEN"})


def compare(rows):
    old,new=[{r["qid"]:dict(r,right=int(r["grade"][0]),both=int(r["grade"]=="1S"))
              for r in rows if r["arm"]==arm} for arm in ("old","new")]
    assert len(old)==len(new)==len(rows)//2
    taken=sorted(k for k,r in new.items() if r["method"] in ("bridge","direct"))
    changed=sorted(k for k in new if old[k]["answer_sha"]!=new[k]["answer_sha"])
    assert set(changed)<=set(taken)
    assert all(old[k]["grade"]==new[k]["grade"] for k in new if k not in changed)
    direct=[k for k in taken if new[k]["method"]=="direct"]
    bridge=[k for k in taken if new[k]["method"]=="bridge"]
    return dict(old=counts(old),new=counts(new),right=paired(new,old),supported=paired(new,old,"both"),
                changed=changed,direct=direct,bridge=bridge,
                old_attempts=sum(int(r["attempted"]) for r in old.values()),
                taken=taken,incorrect=[k for k in taken if not new[k]["right"]],
                out_of_scope=[k for k in taken if new[k]["eligible"]=="neither"],
                without_scope_label=[k for k in taken if not new[k]["eligible"]],
                flow=dict(Counter(r["status"] for r in new.values())),
                attempts=sum(int(r["attempted"]) for r in new.values()),
                gained=sorted(k for k in new if new[k]["right"]>old[k]["right"]),
                lost=sorted(k for k in new if new[k]["right"]<old[k]["right"]))


def verify():
    rows=csvrows(HERE/"results.csv")
    decisions=votes(HERE)
    base={r["qid"]:r for r in csvrows(PREV/"results.csv") if r["arm"]=="new"}
    for r in rows:
        k=r["qid"]
        if r["panel"]=="dev" and (r["arm"]=="old" or r["id"]==base[k]["id"]):
            assert all(r[c]==base[k][c] for c in ("id","answer_sha","grade","cluster","eligible"))
        else:
            assert r["grade"]==decisions[r["id"]][0]
    report={}
    for part,n in (("dev",467),("B",36)):
        sub=[r for r in rows if r["panel"]==part]
        assert len(sub)==2*n
        field="group" if part=="dev" else "eligible"
        report[part]={"all":compare(sub)}
        for t in sorted({r[field] for r in sub}):
            report[part][t]=compare([r for r in sub if r[field]==t])
    citations=csvrows(HERE/"citations.csv")
    assert {r["qid"] for r in rows if r["method"] in ("bridge","direct")}=={r["qid"] for r in citations}
    index={(r["qid"],r["arm"]):r for r in rows}
    assert len(index)==len(rows)
    diagnoses=csvrows(HERE/"coverage_B.csv")
    assert len(diagnoses)==36
    for item in diagnoses:
        entry=index[item["qid"],"new"]
        assert entry["panel"]=="B" and entry["method"]==item["new"]
        assert all(entry[x]==item[x] for x in ("cluster","eligible","route","status"))
        assert int(item["units"])-int(item["hits"])==len(list(filter(None,item["missing"].split("|"))))
    records=csvrows(HERE/"contributions.csv")
    expected={r["qid"] for r in rows if r["attempted"]=="1" or r["status"]=="verified"}
    assert len(records)==len(expected) and {r["qid"] for r in records}==expected
    for record in records:
        k=record["qid"]
        old,new=index[k,"old"],index[k,"new"]
        assert int(record["changed"])==(old["answer_sha"]!=new["answer_sha"])
        assert all(new[x]==record[x] for x in ("method","status","proof","panel"))
        for arm in ("old","new"):
            assert index[k,arm]["calls"]==record[arm+"_calls"]
            assert index[k,arm]["attempted"]==record[arm+"_read"]
        steps=[c for c in citations if c["qid"]==k]
        assert sum(int(c["edges"]) for c in steps)==int(record["proof_edges"])
        assert sum(int(c["extracted"]) for c in steps)==int(record["model_edges"])
    return report


if __name__=="__main__":
    if "--export" in sys.argv:
        export()
    report=verify()
    if "--export" in sys.argv:
        (HERE/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
    assert report==read(HERE/"report.json")
    for p,value in report.items():
        print(p,value["all"])
