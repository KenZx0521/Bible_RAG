"""Private, offline side-by-side viewer of both versions. No data leaves the machine."""
import json

from path_review import HERE, OUT, PREV, prev, matched, csvrows, read, sha, Verses
from series_review import ROOT, revision
from metrics import votes
from viewer import PAGE
from chapter_score import grades


def main():
    oldnotes = votes(prev.PREV) | votes(prev.HERE) | votes(PREV) | grades()
    notes = votes(HERE)
    finalnotes = votes(HERE/"series")
    fixed = votes(HERE/"final")
    audit = {r["qid"]:r for r in csvrows(HERE/"final/results.csv") if r["arm"]=="new"}
    refs = Verses()
    first = {(x["qid"],x["arm"]):x for x in csvrows(HERE/"results.csv")}
    final = {(x["qid"],x["arm"]):x for x in csvrows(HERE/"series/results.csv")}
    titles = dict(S="已見家系 S",N="首版保留 N · 第二版已見",J="第二版保留 J",
                  V3="複雜題 V3",P="先導 P",H="家系 H",W="家系 W",T="王室 T",F="特定題型 F",R="指定章節 R")
    groups = {g:{} for g in titles}
    answers = {}
    for part in ("dev","N","J"):
        for k, _, (q,ref), a,b in (revision(part) if part=="J" else matched(part)):
            data = dict(q=q,ref=ref,arms={})
            variants = [("old",a,final[k,"old"])]
            if part!="J":
                variants.append(("first",b,first[k,"new"]))
                b = read(ROOT/"candidate"/(k+".json"))
            variants.append(("last",b,final[k,"new"]))
            variants.append(("fixed",read(ROOT/"final"/(k+".json")),audit[k]))
            for name,row,entry in variants:
                code, grade = entry["id"],entry["grade"]
                assert sha(row["answer"])==entry["answer_sha"]
                reviews = [d[code] for d in (oldnotes,notes,finalnotes,fixed) if code in d]
                assert reviews and reviews[0][0]==grade, (k,grade,reviews)
                reasons = [f"{i}　{note}" for i,note in reviews]
                answers[code] = [row["answer"],reasons,refs.find(row["answer"])]
                sources = "|".join(s["id"] for s in row["sources"])
                evidence = "|".join(row.get("aux_card",{}).get("evidence",[]))
                label = (entry["proof"] or entry["method"])+"　模型呼叫 "+entry["calls"]+" 次"
                edges = row["retrieval_stats"].get("grounding",{}).get("edges",[])
                if edges:
                    label+="　"+"，".join(e["source"]+"的"+e["relation"]+"為"+e["target"] for e in edges)
                data["arms"][name] = [code,grade[0],grade[1],"",sources,evidence,label,"","",entry["cluster"]]
            groups[final[k,"new"]["group"]][k]=data
    modes = {g:[f"{t} · {len(groups[g])} 題","old","fixed"] for g,t in titles.items()}
    page = PAGE[:PAGE.index("const modes=")]+"const modes="+json.dumps(modes,ensure_ascii=False)+";\n"
    page += 'const labels={old:"第三輪基準",first:"親屬路徑首版",last:"第二版含逐代鏈",fixed:"引文修正後回歸"};\n'+PAGE[PAGE.index("function options"):]
    page = page.replace("GraphRAG 補測","GraphRAG 親屬路徑").replace("召回提高仍錯","回答有變動")
    page = page.replace("讀題達上限","右側仍錯").replace("length:l[7]||r[7]","length:r[1]==='0'")
    page = page.replace("miss:+r[3]>+l[3]&&r[1]==='0'","miss:l[0]!==r[0]")
    raw = json.dumps([groups,answers],ensure_ascii=False,separators=(",",":")).replace("<",chr(92)+"u003c")
    (OUT/"review.html").write_text(page.replace("/*INPUT*/",raw))
    print(sum(map(len,groups.values())), "questions,", len(answers), "distinct answers")


if __name__=="__main__":
    main()
