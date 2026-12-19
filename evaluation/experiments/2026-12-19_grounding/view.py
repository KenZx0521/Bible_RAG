"""Build a private offline reviewer using the existing review layout; no network or raw text in Git."""
import json
from pack import HERE, OUT, csvrows, read, sha, Verses, panel
from viewer import PAGE


def main():
    grades={}
    for f in HERE.glob("grade_*.md"):
        for line in f.read_text().split("```tsv")[1].split("```")[0].strip().splitlines():
            key,grade,why=line.split(maxsplit=2)
            grades[key]=(grade,why)
    grid=Verses()
    refs={k:pair for group in ("P","H","DIS","KIN","TO","MH") for k,pair in panel(group).items()}
    groups={"V3":{},"P":{},"H":{}}
    records={}
    labels={"base":"原後端","candidate":"補查及引文定位","local":"只加同節核對","revised":"追加模型複核",
            "quoted":"程式附原文","D1":"原研究流程","D1local":"D1 只加核對","enhanced":"D1 加補查及引文定位",
            "D1review":"D1 追加模型複核","D1quoted":"D1 程式附原文"}
    for r in csvrows(HERE/"results.csv"):
        k,a,key=r["qid"],r["arm"],r["id"]
        item=read(OUT/a/(k+".json"))
        q,ref=refs[k]
        text=item["answer"]
        grade,why=grades[key]
        assert sha(text)==r["answer_sha"] and grade==r["grade"]
        records[key]=[text,[why],grid.find(text)]
        group="V3" if k.startswith("V3") else k[0]
        entry=groups[group].setdefault(k,dict(q=q,ref=ref,arms={}))
        n=int(r["add"])
        ids=r["source_ids"].split("|")
        extra="|".join(ids[-n:]) if n else ""
        original="|".join(ids[:-n] if n else ids)
        method=f'{r["method"]}　補查 {n} 段'
        if r["calls"]:
            method+=f'　呼叫 {r["calls"]} 次'
        entry["arms"][a]=[key,grade[0],grade[1],r["steps"],original,extra,method,"",r["prior"][:1],r["cluster"]]
    modes=dict(V3=["複雜題 · 154 題","base","candidate"],P=["開發家系 · 34 題","base","local"],
               H=["保留題 · 35 題","base","candidate"])
    page=PAGE[:PAGE.index('const modes=')]+"const modes="+json.dumps(modes,ensure_ascii=False)+";\n"
    page+="const labels="+json.dumps(labels,ensure_ascii=False)+";\n"+PAGE[PAGE.index('function options'):]
    page=page.replace('卡片與核對經節','新增段落順序').replace('GraphRAG 補測','GraphRAG 作答改良')
    page=page.replace('召回提高仍錯','後端召回提高仍錯').replace('讀題達上限','本輪出現未核實提示')
    page=page.replace('length:l[7]||r[7]',"length:[l,r].some(t=>/未核實|未能核實/.test(answers[t[0]][0]))")
    raw=json.dumps([groups,records],ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    (OUT/"review.html").write_text(page.replace("/*INPUT*/",raw))
    print(len(records),"distinct responses")


if __name__=="__main__":
    main()
