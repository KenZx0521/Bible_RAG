"""Offline answer pairs. Keep the model response and RCUV text in the private workspace."""
import json

from review import HERE, PREV, OUT, prev, pairs, Verses, csvrows, sha, read
from metrics import votes
from viewer import PAGE
from chapter_review import revised
from chapter_score import grades


def main():
    notes = votes(prev.PREV) | votes(PREV) | votes(HERE)
    refs = Verses()
    ledger = {(x["qid"],x["arm"]): x for x in csvrows(HERE/"results.csv")}
    titles = dict(W="已見家系 W", S="獨立保留 S", F="特定題型 F", T="王室 T", V3="複雜題 V3",
                  P="開發家系 P",H="開發家系 H")
    groups = {g:{} for g in titles}
    answers = {}
    for part in ("dev","S","F"):
        for k, _, (q, ref), a,b in pairs(part):
            data = dict(q=q,ref=ref,arms={})
            for name,row in (("old",a),("new",b)):
                entry = ledger[k,name]
                code, grade = entry["id"],entry["grade"]
                assert notes[code][0]==grade and sha(row["answer"])==entry["answer_sha"]
                answers[code] = [row["answer"],[notes[code][1]],refs.find(row["answer"])]
                sources = "|".join(s["id"] for s in row["sources"])
                evidence = "|".join(row.get("aux_card",{}).get("evidence",[]))
                label = entry["proof"] or entry["method"]
                if entry["selection"]=="decline":
                    label += "　放棄候選"
                label += "　模型呼叫 "+entry["calls"]+" 次"
                data["arms"][name] = [code,grade[0],grade[1],entry["selection"],sources,evidence,label,
                                      "","",entry["cluster"]]
            groups["V3" if k.startswith("V3") else k[0]][k]=data
    notes.update(grades())
    reg = {x["qid"]:x for x in csvrows(HERE/"regression.csv")}
    for k,item,(q,ref),a,b in revised():
        if k.startswith("R"):
            group="R"
            titles["R"]="指定章節 R"
            groups.setdefault("R",{})[k]=dict(q=q,ref=ref,arms={})
        else:
            group="V3" if k.startswith("V3") else k[0]
        target=groups[group][k]["arms"]
        for name,row in (("old",a),("chapter",b),("final",read(OUT/"final"/(k+".json")))):
            if name=="old" and name in target:
                continue
            key=prev.code(k,row)
            grade,note=notes[key]
            if name=="final":
                assert grade==reg[k]["final"] and key==reg[k]["id"]
            answers[key]=[row["answer"],[note],refs.find(row["answer"])]
            audit=row["retrieval_stats"].get("grounding",{})
            label=audit.get("proof",audit.get("method","原流程"))+"　模型呼叫 "+str(len(row["calls"]))+" 次"
            target[name]=[key,grade[0],grade[1],"", "|".join(s["id"] for s in row["sources"]),
                          "|".join(row.get("aux_card",{}).get("evidence",[])),label,"","",reg[k]["cluster"]]
    modes = {g:[f"{t} · {len(groups[g])} 題","old","new" if g=="S" else "final"] for g,t in titles.items()}
    page = PAGE[:PAGE.index("const modes=")]+"const modes="+json.dumps(modes,ensure_ascii=False)+";\n"
    page += 'const labels={old:"第二輪家系核對",new:"第三輪定版",chapter:"放行指定章節",final:"最終回歸"};\n'+PAGE[PAGE.index("function options"):]
    page = page.replace("GraphRAG 補測","GraphRAG 語意核對").replace("召回提高仍錯","回答有變動")
    page = page.replace("讀題達上限","右側仍錯").replace("length:l[7]||r[7]","length:r[1]==='0'")
    page = page.replace("miss:+r[3]>+l[3]&&r[1]==='0'","miss:l[0]!==r[0]").replace("(step?","(false?")
    raw = json.dumps([groups,answers],ensure_ascii=False,separators=(",",":")).replace("<",chr(92)+"u003c")
    (OUT/"review.html").write_text(page.replace("/*INPUT*/",raw))
    print(sum(map(len,groups.values())), "questions,", len(answers), "distinct answers")


if __name__=="__main__":
    main()
