"""Verify private answers, then publish only IDs, hashes, grades and proof statistics."""
from collections import Counter
import json
import sys

from verify_review import HERE, OUT, PREV, prev, pairs, read, csvrows, sha, Verses
from metrics import votes, metadata
from score import paired, write


def audit(k, a, b, grid):
    assert [x["id"] for x in a["sources"]]==[x["id"] for x in b["sources"]], k
    assert [x.get("context") for x in a["sources"]]==[x.get("context") for x in b["sources"]], k
    assert metadata(a)==metadata(b)
    info = b["retrieval_stats"].get("answer_verification",{})
    if info:
        assert info["draft_sha"]==sha(a["answer"])
    changed = a["answer"]!=b["answer"]
    assert changed == (info.get("status") in ("path","children","name","citation","regenerated")), k
    assert not changed or metadata(a)[0]=="generated", k
    assert b["calls"][:len(a["calls"])]==a["calls"]
    assert len(b["calls"])==len(a["calls"])+int(info.get("called",False)), k
    for c in set(b["calls"]):
        cached=read(OUT/"cache"/(c+".json"))
        assert c==sha(json.dumps([cached["kind"],cached["params"]],sort_keys=True))
        assert cached.get("finish") in (None,"stop"), (k,c,cached.get("finish"))
    if info.get("called"):
        call=read(OUT/"cache"/(b["calls"][-1]+".json"))
        msg=json.loads(call["params"]["messages"][-1]["content"])
        assert msg["初稿"]==a["answer"] and set(msg)=={"問題","初稿","經文"}
        if info["status"]=="regenerated":
            proposal=json.loads(call["answer"])["parts"]
            assert len(proposal)==len(msg["問題"])==len(info["units"])
            lines=dict(msg["經文"])
            for part,u in zip(proposal,info["units"]):
                text=lines[part["verse"]]
                assert part["span"] in text and text==grid.text[u.split("-")[0]]
    citations=[]
    refs=grid.find(b["answer"])
    for u in info.get("units",[]):
        key=u.split("-")[0]
        text=" ".join(grid.text[key].split())
        assert any(text in " ".join(s["context"].split()) for s in a["sources"]), (k,u,text)
        assert key in refs, (k,u,refs)
        citations.append(dict(qid=k,method=info["status"],unit=u,verse_sha=sha(text)))
    assert bool(citations)==changed, k
    return citations


def export():
    grid=Verses()
    decisions=votes(HERE)
    rows,citations=[],[]
    used=set()
    for part in ("dev","A","D"):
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
                trace=row["retrieval_stats"].get("answer_verification",{})
                rows.append(dict(qid=k,panel=part,group="V3" if k.startswith("V3") else k[0],
                    cluster=item["cluster"],eligible=item["eligible"],kind=item.get("kind",""),arm=arm,id=uid,
                    answer_sha=sha(row["answer"]),grade=grade,calls=len(row["calls"]),method=method,
                    proof=kind,route=route,status=trace.get("status","bypass"),
                    attempted=int(trace.get("called",False)),issues="|".join(trace.get("issues",[])),
                    witnesses=len(trace.get("units",[]))))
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
    assert all(int(new[k]["calls"])==int(old[k]["calls"])+int(new[k]["attempted"]) for k in new)
    return dict(old=counts(old),new=counts(new),right=paired(new,old),supported=paired(new,old,"both"),
                changed=changed,incorrect=[k for k in changed if not new[k]["right"]],
                supported_gained=[k for k in changed if new[k]["both"]>old[k]["both"]],
                supported_lost=[k for k in changed if new[k]["both"]<old[k]["both"]],
                flow=dict(Counter(r["status"] for r in new.values())),
                attempts=sum(int(r["attempted"]) for r in new.values()),
                gained=[k for k in changed if new[k]["right"]>old[k]["right"]],
                lost=[k for k in changed if new[k]["right"]<old[k]["right"]])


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
    for part,n in (("dev",503),("A",36),("D",12)):
        sub=[r for r in rows if r["panel"]==part]
        assert len(sub)==2*n
        field="group" if part=="dev" else "eligible"
        report[part]={"all":compare(sub)}
        for t in sorted({r[field] for r in sub}):
            report[part][t]=compare([r for r in sub if r[field]==t])
    citations=csvrows(HERE/"citations.csv")
    assert Counter(r["qid"] for r in citations)==Counter({r["qid"]:int(r["witnesses"]) for r in rows
                                                            if r["arm"]=="new" and int(r["witnesses"])})
    assert len({(r["qid"],r["arm"]) for r in rows})==len(rows)==1102
    index = {r["qid"]: r for r in rows if r["arm"]=="new"}
    changes = csvrows(HERE/"contributions.csv")
    expected = {k for k,r in index.items() if int(r["witnesses"]) or int(r["attempted"])}
    assert {r["qid"] for r in changes} == expected and len(changes) == len(expected)
    for item in changes:
        k=item["qid"]
        r=index[k]
        assert all(r[field]==item[field] for field in ("status","issues","panel"))
        assert int(item["changed"]) == bool(int(r["witnesses"]))
        assert r["attempted"]==item["called"] and r["calls"]==item["new_calls"]
        assert int(item["old_calls"])+int(item["called"])==int(item["new_calls"])
    for panel,n in (("A",36),("D",12)):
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
