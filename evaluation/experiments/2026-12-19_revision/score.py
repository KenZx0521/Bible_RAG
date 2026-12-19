"""Bind grades to original response hashes, export a portable table, reproduce contrasts."""
import csv
import json
import sys
from collections import Counter
from statistics import mean
from functools import lru_cache

import numpy as np

from blind import HERE, OUT, EXP, csvrows, lines, read, sha

SETS = {"archive":880, "v3":462, "pilot":102, "cards":188, "graphs":105, "components":924}


def reviews(name):
    result = {}
    for line in (HERE / f"review_{name}.tsv").read_text().splitlines():
        key, code, note = line.split(maxsplit=2)
        assert len(key)==12 and key not in result and len(code)==2 and note
        assert code[0] in "01" and code[1] in "SEN", line
        result[key] = code
    return result


def consensus():
    a,b = reviews("A"),reviews("B")
    assert a.keys()==b.keys() and len(a)==275
    conflicts = {k for k in a if a[k]!=b[k]}
    final = reviews("decision")
    assert final.keys()==conflicts, (set(final)-conflicts,conflicts-set(final))
    return {**a, **final}


def write(path, rows):
    with path.open("w",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def get_calls(name):
    groups={"v3":["v3"], "pilot":["pilot","pilot/extra"], "cards":["cards"],
            "graphs":["cards","graphs"], "components":["v3","components/extra"]}
    raw = [r for g in groups[name] for r in lines(OUT / g / "calls.jsonl")]
    calls={r["key"]:r for r in raw}
    assert len(calls)==len(raw)
    for r in calls.values():
        assert sha(r["content"])==r["hash"]
    return calls


def export():
    grades = consensus()
    first,second,decisions = (reviews(i) for i in ("A","B","decision"))
    trace=read(OUT/"fixed_units.json")
    assert grades.keys()=={x["id"] for x in read(OUT/"archive/key.json")}
    for group in ("pilot","kin","main","other"):
        if group in ("main","other"):
            left, right = reviews(group+"_a"), reviews(group+"_b")
            assert not left.keys() & right.keys()
            new = left | right
        else:
            new = reviews(group)
        assert new.keys()=={x["id"] for x in read(OUT/group/"key.json")}
        assert not grades.keys() & new.keys()
        grades.update(new)
    pilot={r["qid"]:r for r in read(HERE/"pilot.json")}
    literal={r["qid"]:int(bool(r["walk"].get("L"))) for r in lines(OUT/"pilot/sources.jsonl")}
    recall={(r["run"],r["qid"],r["arm"]):r for r in csvrows(HERE/"recall.csv")}
    groups={r["qid"]:r["group"] for r in csvrows(EXP/"baseline.csv")}
    rows=[]
    for name,n in SETS.items():
        data=read(OUT/name/"key.json")
        assert len(data)==n
        calls = get_calls(name) if name!="archive" else {}
        if name!="archive":
            path = "extended.json" if name in ("pilot","components") else "answers.json"
            actual={(r["qid"],r["arm"]):r for r in read(OUT/name/path)}
            assert len(actual)==n
        for r in data:
            k,arm,code=r["qid"],r["arm"],r["id"]
            if name!="archive":
                text=actual[k,arm]["answer"]
                assert sha(text)==r["sha"] and code==sha(k+"\0"+text)[:12]
            ids=r.get("calls",[r["key"]] if r.get("key") else [])
            used=[calls[key] for key in ids]
            lookup = recall.get((name,k,arm),{})
            if lookup:
                assert lookup["initial"]=="|".join(r["sources"])
            def count(col):
                return sum(c["usage"][col] for c in used) if name!="archive" else ""
            method=r.get("method","")
            initial = "|".join(r.get("sources",[]))
            units = r.get("units",[])
            if name in ("cards","graphs"):
                initial = recall["v3",k,"D1"]["initial"]
                units = trace[f"{name}/{k}/{arm}"]
                method = "generated" if ids else r.get("branch","checked")
            grade,citation=grades[code]
            if name!="archive" and not text:
                assert grade=="0"
            rows.append(dict(run=name,qid=k,arm=arm,round=r.get("round",1),
                cluster=pilot[k]["group"] if name=="pilot" else lookup.get("cluster",groups.get(k)),
                id=code,answer_sha256=r["sha"],right=grade,cite=citation,original=r.get("original",""),
                review_A=first.get(code,""),review_B=second.get(code,""),decision=decisions.get(code,""),
                eligible=pilot[k]["eligible"] if name=="pilot" else "",
                literal=literal[k] if name=="pilot" else "",method=method,reason=r.get("reason",""),
                status=r.get("status",""),has_card=r.get("has_card",""),derived=r.get("derived",""),
                edges=r.get("edges",""),branch=r.get("branch",""),verified=r.get("verified",""),
                steps=lookup.get("steps",""),all_hit=lookup.get("all_hit",""),
                initial=initial,supplement="|".join(units),
                calls=len(used) if name!="archive" else "",input_tokens=count("prompt_tokens"),
                output_tokens=count("completion_tokens"),chars=r.get("chars",""),
                truncated="|".join(c["stage"] for c in used if c["finish"]=="length"),
                prompt_keys="|".join(ids)))
    assert {r["id"] for r in rows}==grades.keys()
    write(HERE/"scores.csv",rows)


@lru_cache(None)
def weights(n):
    return np.random.default_rng(20261217).multinomial(n,[1/n]*n,size=10000)


def paired(a,b,metric="right"):
    assert a.keys()==b.keys() and a
    keys=sorted(a)
    assert all(a[k]["cluster"]==b[k]["cluster"] for k in keys)
    d=np.array([float(a[k][metric])-float(b[k][metric]) for k in keys])
    names,ix,count=np.unique([a[k]["cluster"] for k in keys],return_inverse=True,return_counts=True)
    w=weights(len(names))
    dist=100*(w@np.bincount(ix, weights=d))/(w@count)
    return dict(n=len(d),groups=len(names),up=int((d>0).sum()),down=int((d<0).sum()),
                pp=round(float(100*d.mean()),4),ci=np.percentile(dist,[2.5,97.5]).round(4).tolist())


def summary(rows):
    assert Counter(r["run"] for r in rows)==SETS
    assert len({(r["run"],r["qid"],r["arm"],r["round"]) for r in rows})==len(rows)
    assert all(r["cluster"] and r["right"] in ("0","1") and r["cite"] in "SEN" for r in rows)
    assert len({r["id"] for r in rows})==len({(r["qid"],r["answer_sha256"]) for r in rows})
    for r in rows:
        r["right_S"] = int(r["right"] + r["cite"] == "1S")
    data={}
    def table(run,arms,compare,part="all",test=lambda r:True,i=1):
        subset=[r for r in rows if r["run"]==run and r["round"]==str(i) and test(r)]
        group={a:{r["qid"]:r for r in subset if r["arm"]==a} for a in arms.split()}
        if run=="pilot":
            group["signal"]={k:group["L0" if r["literal"]=="1" else "N"][k] for k,r in group["N"].items()}
        result={}
        for a,x in group.items():
            sub=list(x.values())
            item=dict(n=len(sub),groups=len({r["cluster"] for r in sub}),right=sum(int(r["right"]) for r in sub),
                      cite=dict(Counter(r["cite"] for r in sub)),right_S=sum(r["right"]+r["cite"]=="1S" for r in sub))
            if run=="archive":
                item["old"]=sum(int(r["original"]) for r in sub)
            else:
                item["calls"]=sum(int(r["calls"]) for r in sub)
                item["tokens"]=[round(mean(int(r[f]) for r in sub),1) for f in ("input_tokens","output_tokens")]
                item["truncated"]=dict(Counter(s for r in sub for s in r["truncated"].split("|") if s))
            if sub[0]["steps"]:
                item["step_pct"]=round(100*mean(float(r["steps"]) for r in sub),4)
                item["all"]=sum(int(r["all_hit"]) for r in sub)
            if run in ("v3","pilot","components"):
                item["branches"]={m:[sum(int(r["right"]) for r in sub if r["method"]==m),
                                     sum(r["method"]==m for r in sub)] for m in ("checked","event","generated")}
            if run=="graphs":
                item["verified"]=sum(int(r["verified"]) for r in sub)
            result[a]=item
        for comp in compare.split():
            a,b=map(group.get,comp.split("-"))
            result[comp]=paired(a,b)
            result[comp+"_right_S"]=paired(a,b,"right_S")
            if next(iter(a.values()))["steps"]:
                for m in ("steps","all_hit"):
                    result[comp+"_"+m]=paired(a,b,m)
                result[comp]["up_both_wrong"]=[k for k in a if float(a[k]["steps"])>float(b[k]["steps"])
                                               and a[k]["right"]==b[k]["right"]=="0"]
                result[comp]["up_still_wrong"]=[k for k in a if float(a[k]["steps"])>float(b[k]["steps"])
                                               and a[k]["right"]=="0"]
        data[f"{run}/{part}/{i}"]=result
    table("v3","N L0 D1","D1-N L0-N D1-L0")
    for part,kin in (("kin",True),("nonkin",False)):
        table("v3","N L0 D1","D1-N L0-N",part,lambda r:("KIN" in r["qid"])==kin)
    table("pilot","N L0 D1","D1-N L0-N signal-N signal-L0 signal-D1")
    table("pilot","N L0 D1","D1-N L0-N","strict",lambda r:r["cluster"] not in ("F02","F05","F10","F11"))
    for part in ("checked","event","neither"):
        table("pilot","N L0 D1","",part,lambda r:r["eligible"]==part)
    table("components","D0 D1 Z0 Z1 core bm25","D0-Z0 D1-Z1 D1-D0 Z1-Z0 bm25-core")
    table("graphs","stored revised extended","revised-stored extended-revised extended-stored")
    for part,f in [("all",lambda r:True),("card",lambda r:r["has_card"]=="1"),
                   ("derived",lambda r:r["derived"]=="1"),
                   ("edge",lambda r:r["qid"][-3:] in ("A06","B13","B19")),
                   ("rest",lambda r:r["derived"]=="1" and r["qid"][-3:] not in ("A06","B13","B19"))]:
        table("cards","sources verses relations conclusion","verses-sources relations-verses conclusion-relations",part,f)
    for branch in ("checked","event"):
        table("cards","verbalize direct","direct-verbalize",branch,lambda r:r["branch"]==branch)
    for i in (1,2):
        for part,test in [("kin", lambda r:r["qid"].startswith("V3_")),
                          ("family",lambda r:r["qid"].startswith("F")),
                          ("challenge",lambda r:r["qid"].startswith("C")),
                          ("all",lambda r:True)]:
            table("archive","plain linked checked event","linked-plain checked-linked event-checked",part,test,i)
        episodes={r["qid"] for r in csvrows(EXP/"baseline.csv") if r["method"]=="event"}
        table("archive","plain quotes steps full event","steps-quotes full-steps event-full","episodes",
              lambda r:r["qid"] in episodes,i)
    a,b=reviews("A"),reviews("B")
    data["agreement"]=dict(n=len(a),whole=sum(a[k][0]==b[k][0] for k in a),
                           cite=sum(a[k][1]==b[k][1] for k in a),joint=sum(a[k]==b[k] for k in a))
    return data


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Please run with assertions enabled")
    if "--local" in sys.argv:
        export()
    data=summary(csvrows(HERE/"scores.csv"))
    path=HERE/"summary.json"
    if "--local" in sys.argv:
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")
    assert read(path)==data
    for k,v in data.items():
        if "/all/" in k or k=="agreement":
            print(k, {a:r["right"] for a,r in v.items() if isinstance(r,dict) and "right" in r} or v)
