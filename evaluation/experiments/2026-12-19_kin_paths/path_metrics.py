"""Verify the private replay and export a portable, answer-free ledger."""
import json
import re
import sys

from path_review import HERE, OUT, PREV, prev, matched, csvrows, read, sha, Verses
from metrics import votes, metadata
from score import paired, write


def audit(k, a, b, grid, root=OUT, *, record_heading=False):
    method, kind, _ = metadata(b)
    chosen = method == "paths"
    assert chosen == (a["answer"]!=b["answer"])
    calls = [c for c in b["calls"] if c!=b.get("event_choice")]
    assert calls==(a["calls"][:len(calls)] if chosen else a["calls"])
    for c in set(a["calls"]+b["calls"]):
        cached=read(root/"cache"/(c+".json"))
        assert c==sha(json.dumps([cached["kind"],cached["params"]],sort_keys=True))
        assert cached.get("finish") in (None,"stop"),(k,c,cached.get("finish"))
    if not chosen:
        return []
    edges = b["retrieval_stats"]["grounding"]["edges"]
    units = b["aux_card"]["evidence"]
    assert set(units) == {unit for edge in edges for unit in edge["units"]}
    blocks = re.findall(r"「(.*?)」【([^】]+)】", b["answer"])
    assert len(units)==len(blocks)
    citations = []
    for unit,(quote,label) in zip(units,blocks):
        key = unit.split("-")[0]
        text = " ".join(grid.text[key].split())
        assert list(grid.find(label))[0]==key and label.endswith(":"+unit.rsplit(".",1)[1])
        if quote!=text:
            assert record_heading and quote.startswith(text) and re.fullmatch(r" 【[^【】]+】",quote[len(text):])

        assert any(text in " ".join(s["context"].split()) for s in a["sources"])
        steps = [e for e in edges if unit in e["units"]]
        assert all(e["source"] in text and e["target"] in text for e in steps)
        citations.append(dict(qid=k,unit=unit,verse_sha=sha(text),edges=len(steps),exact=int(quote==text)))
    return citations


def export(parts):
    grid = Verses()
    decisions = votes(HERE)
    used = set()
    rows, citations = [], []
    for part in parts:
        for k,item,_,a,b in matched(part):
            citations.extend(audit(k,a,b,grid))
            for arm,row in (("old",a),("new",b)):
                uid = prev.code(k,row)
                if part=="dev" and (arm=="old" or a["answer"]==b["answer"]):
                    grade = item["grade"]
                    if uid in decisions:
                        used.add(uid)
                        if grade!=decisions[uid][0]:
                            print("Previous grade retained",k,grade,decisions[uid])
                else:
                    grade = decisions[uid][0]
                    used.add(uid)
                method,kind,route = metadata(row)
                rows.append(dict(qid=k,panel=part,group="V3" if k.startswith("V3") else k[0],
                    cluster=item["cluster"],eligible=item["eligible"],kind=item.get("kind",""),
                    arm=arm,id=uid,answer_sha=sha(row["answer"]),grade=grade,calls=len(row["calls"]),
                    method=method,proof=kind,route=route,event_choice=int("event_choice" in row)))
    assert used==decisions.keys(),used.symmetric_difference(decisions)
    write(HERE/"results.csv", rows)
    write(HERE/"citations.csv", citations)


def count(table):
    values=list(table.values())
    return dict(right=sum(r["right"] for r in values),supported=sum(r["both"] for r in values),
                calls=sum(int(r["calls"]) for r in values),**{
                    c:sum(r["grade"][1]==c for r in values) for c in "SEN"})


def compare(rows):
    arms = []
    for side in ("old","new"):
        arms.append({r["qid"]:dict(r,right=int(r["grade"][0]),both=int(r["grade"]=="1S"))
                     for r in rows if r["arm"]==side})
    old,new=arms
    assert len(old)==len(new)==len(rows)//2
    taken = sorted(k for k,r in new.items() if r["method"]=="paths")
    assert taken==sorted(k for k in new if old[k]["answer_sha"]!=new[k]["answer_sha"])
    return dict(old=count(old),new=count(new),right=paired(new,old),supported=paired(new,old,"both"),
                taken=taken,incorrect=[k for k in taken if not new[k]["right"]],
                out_of_scope=[k for k in taken if new[k]["eligible"]=="neither"],
                event_choices=sum(int(r["event_choice"]) for r in new.values()),
                gained=sorted(k for k in new if new[k]["right"]>old[k]["right"]),
                lost=sorted(k for k in new if new[k]["right"]<old[k]["right"]))


def summary(parts):
    rows=csvrows(HERE/"results.csv")
    decisions=votes(HERE)
    base={r["qid"]:r["final"] for r in csvrows(PREV/"regression.csv")}
    base.update({r["qid"]:r["grade"] for r in csvrows(PREV/"results.csv")
                 if r["arm"]=="new" and r["qid"].startswith("S")})
    for r in rows:
        old = r["panel"]=="dev" and r["method"]!="paths"
        assert r["grade"]==(base[r["qid"]] if old else decisions[r["id"]][0])
    report={}
    for p in parts:
        sub=[r for r in rows if r["panel"]==p]
        assert len(sub)==2*{"dev":365,"N":42,"J":24}[p]
        field="group" if p=="dev" else "eligible"
        report[p]={"all":compare(sub)}
        for t in sorted({r[field] for r in sub}):
            report[p][t]=compare([r for r in sub if r[field]==t])
    return report


if __name__=="__main__":
    parts=["dev","N"]
    if "--export" in sys.argv:
        export(parts)
    report=summary(parts)
    if "--export" in sys.argv:
        (HERE/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
    assert report==read(HERE/"report.json")
    for p,t in report.items():
        print(p,t["all"])
