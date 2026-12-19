"""Rebuild the ledger and recompute metrics with the published grade files."""
from collections import Counter, defaultdict
from statistics import mean
import json
import re
import sys

from review import HERE, PREV, OUT, prev, pairs, read, sha, csvrows, Verses
from metrics import votes
from score import paired, write


def method(row):
    stats = row["retrieval_stats"]
    auto = "graph_or_list" if stats.get("kin_calculation",{}).get("text") else "generated"
    return stats.get("grounding",{}).get("method", auto)


def export():
    grid = Verses()
    grades = votes(HERE)
    citations = []
    used = set()
    for part in ("dev","S","F") if (HERE/"grade_F.md").exists() else ("dev","S"):
        for k, item, ref, a,b in pairs(part):
            def sources(r):
                return [s["id"] for s in r["sources"]]
            assert sources(a)==sources(b)
            changed = a["answer"]!=b["answer"]
            accept = b["selection"]=="accept"
            assert changed==accept==(method(b)=="semantic")
            read_once = b["selection"]!="skip"
            if accept:
                assert len(b["calls"])==1
                units = b["aux_card"]["evidence"]
                assert list(grid.find(b["answer"]))==units
                blocks = re.findall(r"「(.*?)」【([^】]+)】", b["answer"])
                assert len(blocks)==len(units)
                for u,(quote,label) in zip(units,blocks):
                    text = " ".join(grid.text[u].split())
                    assert text==" ".join(quote.split()) and list(grid.find(label))==[u]
                    initial = any(text in " ".join(s["context"].split()) for s in a["sources"])
                    citations.append(dict(qid=k,unit=u,sha=sha(text),in_context=int(initial)))
            else:
                assert a["calls"]==b["calls"][int(read_once):]
            for arm, row in [("old",a), ("new",b)]:
                uid = prev.code(k,row)
                if part=="dev":
                    assert item["answer_sha"]==sha(a["answer"])
                if changed or part!="dev":
                    grade = grades[uid][0]
                    used.add(uid)
                else:
                    grade = item["grade"]
                stats = row["retrieval_stats"]
                assert not stats["strategy_errors"]
                for token in row["calls"]:
                    cached = read(OUT/"cache"/(token+".json"))
                    assert token==sha(json.dumps([cached["kind"],cached["params"]], sort_keys=True))
                    assert cached.get("finish") in ("stop",None), (k,token,cached.get("finish"))
                yield dict(qid=k,group=part if part!="dev" else item["group"], kind=item.get("kind",""),eligible=item["eligible"],
                           cluster=item["group"] if part!="dev" else item["cluster"],arm=arm,
                           id=uid,answer_sha=sha(row["answer"]),prior=item.get("grade",""),grade=grade,
                           calls=len(row["calls"]),method=method(row),selection=row.get("selection",""),
                           proof=stats.get("grounding",{}).get("proof",""),route=stats["route_used"])
    assert used==grades.keys()
    write(HERE/"citations.csv",citations)


def summarize(rows):
    previous = {r["qid"]:r for r in csvrows(PREV/"results.csv") if r["arm"]=="new" and r["run"]=="backend"}
    grades = votes(HERE)
    records = {r["qid"]:r for r in rows if r["arm"]=="old"}
    assert len(records)>=325 and len({(r["qid"],r["arm"]) for r in rows})==len(rows)==2*len(records)
    rated = set()
    for r in rows:
        k = r["qid"]
        base = records[k]
        assert r["route"]==base["route"] and r["cluster"]==base["cluster"]
        if k in previous:
            old = previous[k]
            assert base["answer_sha"]==old["answer_sha"] and base["id"]==old["id"]
            assert r["prior"]==old["grade"] and r["cluster"]==old["cluster"]
        if r["id"] in grades:
            assert grades[r["id"]][0]==r["grade"]
            rated.add(r["id"])
        else:
            assert r["grade"]==r["prior"]
        if r["arm"]=="new":
            accept = r["selection"]=="accept"
            assert (r["answer_sha"]!=base["answer_sha"])==accept
            assert int(r["calls"])==(1 if accept else int(base["calls"])+int(r["selection"]=="decline"))
        r.update(right=int(r["grade"][0]),support=int(r["grade"]=="1S"),err=int(r["grade"][1]=="E"))
    assert rated==grades.keys()

    def counts(data):
        families = defaultdict(list)
        for x in data:
            families[x["cluster"]].append(x["right"])
        accepted = [r for r in data if r["method"]!="generated"]
        new = [r for r in data if r["method"]=="semantic"]
        return dict(n=len(data),right=sum(r["right"] for r in data),support=sum(r["support"] for r in data),
                    E=sum(r["err"] for r in data),N=sum(r["grade"][1]=="N" for r in data),
                    group_mean=round(mean(mean(g) for g in families.values()),5),
                    calls=sum(int(r["calls"]) for r in data),direct=len(accepted),
                    direct_right=sum(r["right"] for r in accepted),added=len(new),
                    added_supported=sum(r["support"] for r in new),added_right=sum(r["right"] for r in new),
                    wrong_scope=sum(r["eligible"]=="neither" for r in new),
                    declined=sum(r["selection"]=="decline" for r in data))

    result = {}
    def compare(label, sub):
        a,b = ({r["qid"]:r for r in sub if r["arm"]==arm} for arm in ("old","new"))
        result[label] = dict(old=counts(a.values()),new=counts(b.values()),
              delta={m:paired(b,a,m) for m in ("right","support","err")},
              gains=sorted(k for k in a if a[k]["right"]<b[k]["right"]),
              losses=sorted(k for k in a if a[k]["right"]>b[k]["right"]),
              changed=sorted(k for k in a if a[k]["id"]!=b[k]["id"]),
              regraded=sorted(k for k in a if a[k]["prior"] and a[k]["grade"]!=a[k]["prior"]))
    for g in ("V3","P","H","W","T","S","F"):
        sub = [r for r in rows if ("V3" if r["qid"].startswith("V3_") else r["group"])==g]
        if not sub:
            continue
        compare(g,sub)
        if g=="F":
            for kind in ("direct","paraphrase","control"):
                compare(g+"/"+kind,[r for r in sub if r["kind"]==kind])
        for e in ("checked","event","neither"):
            batch = [r for r in sub if r["eligible"]==e]
            if batch:
                compare(g+"/"+e,batch)
    dev = [dict(r,cluster=("V3" if r["qid"].startswith("V3_") else r["group"])+"/"+r["cluster"])
           for r in rows if r["group"] not in ("S","F")]
    compare("dev",dev)
    assert result["dev"]["old"]["n"]==283 and result["S"]["new"]["n"]==42
    return result


if __name__=="__main__":
    if "--export" in sys.argv:
        write(HERE/"results.csv",list(export()))
    report = summarize(csvrows(HERE/"results.csv"))
    if "--export" in sys.argv:
        (HERE/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
    assert report == read(HERE/"report.json")
    for name,x in report.items():
        if "/" not in name or name.startswith(("S/","F/")):
            print(name, *[(r["right"],r["support"],r["E"],r["direct"],r["calls"])
                         for r in (x["old"],x["new"])],x["regraded"],x["changed"])
