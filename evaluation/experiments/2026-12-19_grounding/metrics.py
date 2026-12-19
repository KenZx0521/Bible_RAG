"""Rebuild the portable long table locally, or validate and recompute the published comparisons."""
import csv
import json
from collections import Counter
from statistics import mean
import sys

from pack import HERE, OUT, sha, read, csvrows
from score import paired, write

PARTS = dict(DIS=39,KIN=35,MH=40,TO=40,P=34,H=35)
PREVIOUS = HERE.parent/"2026-12-19_revision"
NEW = {"revised":"candidate", "D1review":"enhanced","quoted":"candidate","D1quoted":"enhanced"}


def votes():
    ratings={}
    for p in sorted(HERE.glob("grade_*.md")):
        for line in p.read_text().split("```tsv")[1].split("```")[0].strip().splitlines():
            key,grade,reason=line.split(maxsplit=2)
            assert len(key)==12 and key not in ratings and grade in {"1S","1E","1N","0S","0E","0N"} and reason
            ratings[key]=grade
    return ratings


def supplemental():
    h=json.loads((HERE/"holdout.md").read_text().split("```json")[1].split("```")[0])
    return {r["qid"]:r for r in h+read(PREVIOUS/"pilot.json")}


def raw_rows():
    sys.path.insert(0,str(HERE.parent/"2026-12-06_complex_v3"))
    import v3_eval as v
    grid = v.load_verse_index(v.CONTRACTS/"b20261218_cea0f690","b20261218_cea0f690")
    labels={q["qid"]:q for q in v.load_questions()}
    groups = {r["qid"]:r["cluster"] for r in csvrows(PREVIOUS/"recall.csv")}
    plans = supplemental()
    old = {r["qid"]:r for r in csvrows(PREVIOUS/"scores.csv") if r["run"] in ("pilot","v3") and r["arm"]=="D1"}
    for group in PARTS:
        data=read(OUT/"review"/(group+".json"))
        if group not in ("P","H"):
            for suffix in ("2","3"):
                data+=read(OUT/"review"/(group+suffix+".json"))
        if group!="H":
            for entry in list(data):
                if entry["arm"]!="base":
                    continue
                k=entry["qid"]
                new=read(OUT/"local"/(k+".json"))
                baseline=read(OUT/"base"/(k+".json"))
                assert new["sources"]==baseline["sources"] or [s["id"] for s in new["sources"]]==[s["id"] for s in baseline["sources"]]
                if new["retrieval_stats"].get("grounding",{}).get("method")=="local":
                    assert new["answer"]==read(OUT/"candidate"/(k+".json"))["answer"] and not new["calls"]
                else:
                    assert new["calls"]==baseline["calls"] and new["answer"]==baseline["answer"]
                data.append(dict(qid=k,arm="local",id=sha(k+"\0"+new["answer"])[:12],sha=sha(new["answer"])))
            for entry in list(data):
                if entry["arm"]!="D1":
                    continue
                k=entry["qid"]
                new=read(OUT/"D1local"/(k+".json"))
                data.append(dict(qid=k,arm="D1local",id=sha(k+"\0"+new["answer"])[:12],sha=sha(new["answer"])))
        for item in data:
            arm,k=item["arm"],item["qid"]
            src=NEW.get(arm,arm)
            first=read(OUT/src/(k+".json"))
            row=read(OUT/arm/(k+".json"))
            assert item["id"]==sha(k+"\0"+row["answer"])[:12] and item["sha"]==sha(row["answer"])
            assert first["question"]==row["question"]
            prior_grade=""
            if arm=="D1":
                assert old[k]["answer_sha256"]==item["sha"]
                prior_grade=old[k]["right"]+old[k]["cite"]
            calls=first.get("calls",[])
            responses=[read(OUT/"cache"/(i+".json")) for i in calls]
            for key,c in zip(calls,responses):
                assert key==sha(json.dumps([c["kind"],c["params"]],sort_keys=True))
            if row.get("key"):
                quoted=arm in ("quoted","D1quoted")
                folder="quoted_cache" if quoted else "review_cache"
                review=read(OUT/folder/(row["key"]+".json"))
                assert row["key"]==sha(json.dumps(review["params"],sort_keys=True))
                assert review["finish"]=="stop"
                if quoted:
                    import excerpt
                    draft=responses[-1]
                    messages,verses=excerpt.prompt(draft["params"]["messages"][-1]["content"])
                    assert messages==review["params"]["messages"]
                    assert row["answer"]==excerpt.render(review["answer"],verses)
                    responses,calls=responses[:-1],calls[:-1]
                else:
                    assert first["answer"] in review["params"]["messages"][-1]["content"]
                    assert row["answer"]==review["answer"]
                responses.append(review)
                calls=calls+[row["key"]]
            finals=[c for c in responses if c.get("usage")]
            assert all(c["finish"]=="stop" for c in finals)
            hit=""
            if src in ("base","candidate","local"):
                stats=first["retrieval_stats"]
                audit=stats.get("grounding",{})
                method=audit.get("method","graph_or_list" if stats.get("kin_calculation",{}).get("text") else "generated")
                route=stats["route_used"]
                sources=first["sources"]
                ids=[r["id"] for r in sources]
                if k in labels:
                    hit="".join(str(int(x)) for x in v._hops_hit(labels[k],first,grid))
                assert not stats["strategy_errors"]
            else:
                audit=first
                method=audit["method"]
                route=""
                ids=first["ids"]+first.get("added",[])
            extra=audit.get("added",[])
            assert not extra or ids[-len(extra):]==extra
            cite=audit.get("citations",{})
            if arm in ("quoted","D1quoted"):
                cite={"rejected":row["answer"].count("〔引文未核實〕")}
            missing=method=="generated" and not finals and src not in ("D1","D1local")
            yield dict(group=group,qid=k,cluster=groups.get(k) or plans[k]["group"],
                       eligible=plans.get(k,{}).get("eligible",""),arm=arm,id=item["id"],answer_sha=item["sha"],
                       prior=prior_grade,method=method,route=route,source_ids="|".join(ids),add=len(extra),
                       hits=hit,steps=sum(int(x) for x in hit)/len(hit) if hit else "",
                       identified=int(method!="generated"),reviewed=int(arm in ("revised","D1review") and bool(row.get("key"))),
                       draft_matched=cite.get("matched",0),draft_rejected=cite.get("rejected",0),
                       draft_label=cite.get("label_only",0),draft_relocated=cite.get("relocated",0),
                       missing=int(missing),request_ids="|".join(calls),calls=len(calls) if src not in ("D1","D1local") else "",
                       input=sum(c["usage"]["prompt_tokens"] for c in finals) if src not in ("D1","D1local") else "",
                       output=sum(c["usage"]["completion_tokens"] for c in finals) if src not in ("D1","D1local") else "")


def compute(rows, partial=False):
    grades=votes()
    if not partial:
        assert grades.keys()=={r["id"] for r in rows}
    by={}
    for r in rows:
        k,a=r["qid"],r["arm"]
        assert k not in by.setdefault(a,{})
        by[a][k]=r
        if r["id"] not in grades:
            continue
        grade=grades[r["id"]]
        assert r["grade"]==grade
        r.update(right=int(grade[0]),supported=int(grade=="1S"),error=int(grade[1]=="E"),
                 clean=int(grade=="1S" and (not int(r["draft_rejected"]) or int(r["reviewed"]))))
    assert sum(int(r["missing"]) for r in rows)==3
    for a,b in (("candidate","base"),("enhanced","D1")):
        assert by[a].keys()==by[b].keys()
        for k,r in by[a].items():
            original=by[b][k]["source_ids"].split("|")
            ids=r["source_ids"].split("|")
            assert ids[:len(original)]==original and len(ids)==len(original)+int(r["add"])
            if a=="enhanced" and by[b][k]["method"]!="generated":
                assert by[b][k]["id"]==r["id"]
    report={}
    for part,n in dict(V3=154,**PARTS).items():
        keys=[k for k,r in by["base"].items() if (part=="V3" and k.startswith("V3_")) or r["group"]==part]
        assert len(keys)==n
        block={}
        for a,m in by.items():
            selected=[m[k] for k in keys if k in m]
            if not selected or any("right" not in r for r in selected):
                continue
            assert len(selected)==n
            total=lambda key:sum(int(r[key]) for r in selected if r[key]!="")
            item=dict(n=n,groups=len(set(r["cluster"] for r in selected)),
                      **{f:total(f) for f in ["right","supported","error","clean","identified","reviewed",
                                             "add","calls","input","output","missing","draft_rejected",
                                             "draft_matched","draft_label","draft_relocated"]},
                      no_cite=sum(r["grade"][1]=="N" for r in selected),
                      rejected_rows=sum(bool(int(r["draft_rejected"])) for r in selected),
                      used_extra=sum(int(r["add"])>0 for r in selected),
                      direct_wrong=[r["qid"] for r in selected if int(r["identified"]) and not r["right"]],
                      direct_ineligible=[r["qid"] for r in selected if int(r["identified"]) and r["eligible"]=="neither"])
            if selected[0]["hits"]:
                item.update(steps=mean(float(r["steps"]) for r in selected),all_hit=sum("0" not in r["hits"] for r in selected))
            if a=="D1":
                item.update(original=sum(int(r["prior"][0]) for r in selected),
                            regraded=[r["qid"] for r in selected if r["grade"][0]!=r["prior"][0]])
            block[a]=item
        for a,b in (("candidate","base"),("enhanced","D1"),("revised","base"),("D1review","D1"),
                    ("D1local","D1"),("revised","candidate"),("D1review","enhanced"),("local","base"),
                    ("quoted","base"),("D1quoted","D1"),("quoted","candidate"),("D1quoted","enhanced")):
            if a not in block or b not in block:
                continue
            left,right=({k:by[arm][k] for k in keys} for arm in (a,b))
            criteria=["right","supported","error","clean"]
            if a=="candidate" and "steps" in block[a]:
                criteria.append("steps")
            block[a+"-"+b]={f:paired(left,right,f) for f in criteria}
            for label,delta in (("gain",1),("loss",-1)):
                block[a+"-"+b][label]=[k for k in keys if left[k]["right"]-right[k]["right"]==delta]
        report[part]=block
    return report


if __name__=="__main__":
    partial="--partial" in sys.argv
    file=HERE/"results.csv"
    if "--local" in sys.argv:
        grades=votes()
        rows=[dict(**r,grade=grades.get(r["id"],"")) for r in raw_rows()]
        assert len(rows)==154*10+34*6+35*2
        write(file,rows)
    report=compute(csvrows(file),partial)
    for g,info in report.items():
        print(g,{k:(v["right"],v["supported"],v["error"]) for k,v in info.items() if "n" in v})
    target=HERE/"report.json"
    if "--local" in sys.argv and not partial:
        target.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
    if not partial:
        assert read(target)==report
