"""Verify private answers, then publish only IDs, hashes, grades and proof statistics."""
from collections import Counter
import json
import sys

from plan_review import HERE, OUT, PREV, prev, pairs, read, csvrows, sha, Verses
from metrics import votes, metadata
from score import paired, write


def audit(k, a, b, grid):
    assert [(x["id"],x.get("context")) for x in a["sources"]]==[(x["id"],x.get("context")) for x in b["sources"]], k
    assert metadata(a)==metadata(b)
    assert a["retrieval_stats"].get("answer_roles")==b["retrieval_stats"].get("answer_roles")
    assert a["retrieval_stats"].get("answer_verification")==b["retrieval_stats"].get("answer_verification")
    assert a["retrieval_stats"].get("answer_parts")==b["retrieval_stats"].get("answer_parts"), k
    info = b["retrieval_stats"].get("semantic_plan",{})
    assert a["calls"] == b["calls"][:len(a["calls"])]
    assert len(b["calls"])-len(a["calls"]) == int(info.get("called",False)), k
    if info.get("called"):
        item=read(OUT/"cache"/(b["calls"][-1]+".json"))
        assert item["kind"]=="read_or_order"
        inputs = json.loads(item["params"]["messages"][-1]["content"])
        assert set(inputs) == {"問題", "人物"} and inputs["問題"]==a["question"],k
        assert all(name in a["question"] for name in inputs["人物"])
    if info:
        assert info["draft_sha"]==sha(a["answer"])
    changed = a["answer"]!=b["answer"]
    assert changed == (info.get("status")=="corrected"), k
    assert not changed or metadata(a)[0]=="generated", k
    for c in set(b["calls"]):
        cached=read(OUT/"cache"/(c+".json"))
        assert c==sha(json.dumps([cached["kind"],cached["params"]],sort_keys=True))
        assert cached.get("finish") in (None,"stop"), (k,c,cached.get("finish"))
    citations=[]
    if changed:
        refs = grid.find(b["answer"])
        for idx,part in enumerate(info["parts"],1):
            assert part["state"]!="unresolved" and part["units"] and part["conclusion"] in b["answer"],k
            for u in part["units"]:
                key=u.split("-")[0]
                text=" ".join(grid.text[key].split())
                assert any(text in " ".join(s["context"].split()) for s in a["sources"]), (k,u,text)
                assert key in refs, (k,u,refs)
                citations.append(dict(qid=k,ordinal=idx,kind=part["kind"],unit=u,verse_sha=sha(text)))
    assert bool(citations)==changed
    return citations


def export():
    grid=Verses()
    decisions=votes(HERE)
    rows,citations=[],[]
    used=set()
    parents={x["qid"]:x["cluster"] for x in csvrows(PREV/"results.csv") if x["arm"]=="new"}
    for part in ("dev","M","MZ"):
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
                trace=row["retrieval_stats"].get("semantic_plan",{})
                checks=trace.get("parts",[])
                rows.append(dict(qid=k,panel=part,source=item.get("source",""),group="MZ" if part=="MZ" else ("V3" if k.startswith("V3") else k[0]),
                    cluster=parents[item["source"]] if part=="dev" and item.get("source") else item["cluster"],eligible=item["eligible"],kind=item.get("kind",""),arm=arm,id=uid,
                    answer_sha=sha(row["answer"]),grade=grade,calls=len(row["calls"]),method=method,
                    proof=kind,route=route,status=trace.get("status","bypass"),
                    subject=trace.get("subject",""),target=trace.get("target",""),background="|".join(trace.get("background",[])),
                    called=int(trace.get("called",False)),tasks="|".join(trace.get("tasks",[])),
                    direction=trace.get("order",""),event=trace.get("event",""),
                    requirements="|".join(p["kind"] for p in checks),
                    states="|".join(p["state"] for p in checks),
                    witnesses=sum(len(p["units"]) for p in checks) if trace.get("status")=="corrected" else 0))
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
    changed=sorted(k for k in new if old[k]["answer_sha"]!=new[k]["answer_sha"])
    assert all((k in changed)==bool(int(new[k]["witnesses"])) for k in new)
    assert all(old[k]["grade"]==new[k]["grade"] for k in new if k not in changed)
    assert all(int(new[k]["calls"])-int(old[k]["calls"])==int(new[k]["called"]) for k in new)
    return dict(extra=sum(int(x["called"]) for x in new.values()),old=counts(old),new=counts(new),right=paired(new,old),supported=paired(new,old,"both"),
                changed=changed,incorrect=[k for k in changed if not new[k]["right"]],
                supported_gained=[k for k in changed if new[k]["both"]>old[k]["both"]],
                supported_lost=[k for k in changed if new[k]["both"]<old[k]["both"]],
                flow=dict(Counter(r["status"] for r in new.values())),
                baseline_errors=sum(not r["right"] for r in old.values()),
                untouched_errors=sum(not r["right"] and k not in changed for k,r in old.items()),
                altered_correct=sum(old[k]["right"] for k in changed),
                partial=sum("unresolved" in r["states"] and "|" in r["states"]
                            and set(r["states"].split("|"))!={"unresolved"} for r in new.values()),
                gained=[k for k in changed if new[k]["right"]>old[k]["right"]],
                lost=[k for k in changed if new[k]["right"]<old[k]["right"]])


def verify():
    rows=csvrows(HERE/"results.csv")
    decisions=votes(HERE)
    base={r["qid"]:r for r in csvrows(PREV/"results.csv") if r["arm"]=="new"}
    for r in rows:
        k=r["qid"]
        if r["panel"]=="dev" and (r["arm"]=="old" or r["id"]==base[k]["id"]):
            assert all(r[c]==base[k][c] for c in ("id","answer_sha","grade","eligible"))
        else:
            assert r["grade"]==decisions[r["id"]][0]
    report={}
    for part,n in (("dev",637),("M",36),("MZ",12)):
        sub=[r for r in rows if r["panel"]==part]
        assert len(sub)==2*n
        field="group" if part=="dev" else "eligible"
        report[part]={"all":compare(sub)}
        for t in sorted({r[field] for r in sub}):
            report[part][t]=compare([r for r in sub if r[field]==t])
    kin={r["qid"]:r for r in rows if r["arm"]=="new" and r["panel"]=="M" and r["eligible"]=="kin"}
    variants={r["source"]:r for r in rows if r["arm"]=="new" and r["panel"]=="MZ"}
    assert len(kin)==12 and set(kin)==set(variants)
    assert all(kin[k]["cluster"]==variants[k]["cluster"] for k in kin)
    for r in rows:
        if r["panel"]=="dev":
            anchor=base[r["qid"]]
            assert r["cluster"]==base[anchor["source"] or r["qid"]]["cluster"]
    citations=csvrows(HERE/"citations.csv")
    assert Counter(r["qid"] for r in citations)==Counter({r["qid"]:int(r["witnesses"]) for r in rows
                                                            if r["arm"]=="new" and int(r["witnesses"])})
    assert len({(r["qid"],r["arm"]) for r in rows})==len(rows)==1370
    index = {r["qid"]: r for r in rows if r["arm"]=="new"}
    checks=csvrows(HERE/"checks.csv")
    assert Counter(r["qid"] for r in checks) == Counter({k:len(r["states"].split("|"))
                                                      for k,r in index.items() if r["states"]})
    for item in checks:
        entry=index[item["qid"]]
        pos=int(item["ordinal"])-1
        assert entry["requirements"].split("|")[pos]==item["kind"]
        assert entry["states"].split("|")[pos]==item["state"]
        assert (item["state"]=="unresolved") == (not item["units"])
    for panel,n in (("M",36),("MZ",12)):
        coverage=csvrows(HERE/f"coverage_{panel}.csv")
        assert len(coverage)==len({x["qid"] for x in coverage})==n
        for item in coverage:
            entry=index[item["qid"]]
            assert entry["panel"]==item["panel"]==panel
            assert all(entry[k]==item[k] for k in ("cluster","eligible","route","status"))
            assert int(item["units"])-int(item["hits"])==len(list(filter(None,item["missing"].split("|"))))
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
