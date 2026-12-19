"""Verify private answers, then publish only IDs, hashes, grades and proof statistics."""
from collections import Counter
import json
import re
import sys

from extract_review import HERE, OUT, PREV, prev, pairs, read, csvrows, sha, Verses
from metrics import votes, metadata
from score import paired, write


def audit(k, a, b, grid):
    assert [x["id"] for x in a["sources"]]==[x["id"] for x in b["sources"]]
    method, _, _ = metadata(b)
    chosen = method == "extract"
    info = b["retrieval_stats"].get("kin_extraction",{})
    assert chosen == (info.get("status")=="verified") == (a["answer"]!=b["answer"]), k
    assert bool(info.get("called"))==("extraction" in b), (k,info)
    assert info.get("status")!="unavailable"
    calls=[c for c in b["calls"] if c!=b.get("extraction")]
    assert calls==(a["calls"][:len(calls)] if chosen else a["calls"])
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
    extraction=read(OUT/"cache"/(b["extraction"]+".json"))
    source=dict(json.loads(extraction["params"]["messages"][-1]["content"])["經節"])
    proposal=json.loads(extraction["answer"])
    assert proposal["task"]==ground["proof"]
    assert all(link["parent"] in source[link["verse"]] and link["child"] in source[link["verse"]]
               for link in proposal["links"])
    blocks=re.findall(r"「(.*?)」【([^】]+)】",b["answer"])
    assert len(blocks)==len(units)
    citations=[]
    for unit,(quote,label) in zip(units,blocks):
        key=unit.split("-")[0]
        text=" ".join(grid.text[key].split())
        assert quote==text and list(grid.find(label))[0]==key and label.endswith(":"+unit.rsplit(".",1)[1]),(k,unit)
        assert any(text in " ".join(s["context"].split()) for s in a["sources"])
        steps=[e for e in edges if unit in e["units"]]
        assert all(e["source"] in text and e["target"] in text for e in steps)
        citations.append(dict(qid=k,unit=unit,verse_sha=sha(text),edges=len(steps),
                              extracted=sum(e["extracted"] for e in steps)))
    return citations


def export():
    grid=Verses()
    decisions=votes(HERE)
    rows,citations=[],[]
    used=set()
    for part in ("dev","Q"):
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
    taken=sorted(k for k,r in new.items() if r["method"]=="extract")
    assert taken==sorted(k for k in new if old[k]["answer_sha"]!=new[k]["answer_sha"])
    return dict(old=counts(old),new=counts(new),right=paired(new,old),supported=paired(new,old,"both"),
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
    base={r["qid"]:r for r in csvrows(PREV/"final/results.csv") if r["arm"]=="new"}
    for r in rows:
        k=r["qid"]
        if r["panel"]=="dev" and (r["arm"]=="old" or r["method"]!="extract"):
            assert all(r[c]==base[k][c] for c in ("id","answer_sha","grade","cluster","eligible"))
        else:
            assert r["grade"]==decisions[r["id"]][0]
    report={}
    for part,n in (("dev",431),("Q",36)):
        sub=[r for r in rows if r["panel"]==part]
        assert len(sub)==2*n
        field="group" if part=="dev" else "eligible"
        report[part]={"all":compare(sub)}
        for t in sorted({r[field] for r in sub}):
            report[part][t]=compare([r for r in sub if r[field]==t])
    citations=csvrows(HERE/"citations.csv")
    assert {r["qid"] for r in rows if r["method"]=="extract"}=={r["qid"] for r in citations}
    return report


def check_diagnostics():
    scores = {r["qid"]:r for r in csvrows(HERE/"results.csv") if r["arm"]=="new"}
    attempts = {k for k,r in scores.items() if int(r["attempted"])}
    proposals = {r["qid"]:r for r in csvrows(HERE/"proposals.csv")}
    probe = {r["qid"]:r for r in csvrows(HERE/"reader_probe.csv")}
    assert proposals.keys()==probe.keys()==attempts
    citations = csvrows(HERE/"citations.csv")
    for k,r in proposals.items():
        item = scores[k]
        assert r["status"] == item["status"] and r["links"] == item["proposals"]
        assert int(r["matches"]) + int(r["reversed"]) <= int(r["links"])
        cited = [c for c in citations if c["qid"]==k]
        assert sum(int(c["edges"]) for c in cited) == int(r["used"])+int(r["added"])
        assert sum(int(c["extracted"]) for c in cited) == int(r["used"])
        control = probe[k]
        assert int(control["model"]) == bool(cited) == bool(control["model_card_sha"])
        assert int(control["program"]) == bool(control["program_units"]) == bool(control["program_card_sha"])
        assert int(control["same"]) == (control["model_card_sha"]==control["program_card_sha"])
    coverage = csvrows(HERE/"coverage_Q.csv")
    labels = {r["qid"]:r for r in csvrows(HERE/"reference_paths.csv")}
    assert {r["qid"] for r in coverage}=={k for k in scores if scores[k]["panel"]=="Q"}
    assert set(labels)=={r["qid"] for r in coverage if r["eligible"]=="checked"}
    for r in coverage:
        k = r["qid"]
        assert all(r[s]==scores[k][s] for s in ("eligible","status","route"))
        assert 0 <= int(r["hits"]) <= int(r["units"])
        if r["subject_match"]:
            assert int(r["subject_match"]) == (r["names"]==labels[k]["subjects"])
        if r["complete"]:
            assert int(r["complete"]) == (int(r["matched"])==int(r["required"]))
    print("Verified diagnostic rows",len(coverage),"and reader comparisons",len(proposals))


if __name__=="__main__":
    if "--export" in sys.argv:
        export()
    report=verify()
    if "--export" in sys.argv:
        (HERE/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
    assert report==read(HERE/"report.json")
    check_diagnostics()
    for p,value in report.items():
        print(p,value["all"])
