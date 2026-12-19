"""Regenerate the private side-by-side reviewer with the extraction decision and witnesses."""
import json

from bridge_review import HERE, OUT, PREV, prev, pairs, csvrows, read, sha, Verses
from metrics import votes
from viewer import PAGE
from chapter_score import grades


STATUS = {
    "prior_or_route":"前段已答或路由未進入抽取", "scope":"題型或人名不適用",
    "scope_or_coverage":"原文或章節範圍不符", "disconnected":"親子路徑未接通",
    "unavailable":"未取得可讀輸出", "abstain":"模型放棄", "unverified":"未通過核對",
    "verified":"已通過核對",
}


def explain(row, entry):
    stats = row["retrieval_stats"]
    label = [entry["route"], entry["method"], entry["proof"], f'模型呼叫 {entry["calls"]} 次']
    if "kin_extraction" in stats or entry["arm"] == "new":
        label.append(STATUS[entry["status"]])
    edges = stats.get("grounding",{}).get("edges",[])
    for e in edges:
        source = "" if "extracted" not in e else ("模型提出" if e["extracted"] else "程式補足")
        label.append(f'{source} {e["source"]} → {e["target"]}（{e["relation"]}）')
    if "extraction" not in row:
        return "　".join(label), ""
    record = read(OUT/"cache"/(row["extraction"]+".json"))
    data = json.loads(record["params"]["messages"][-1]["content"])
    reader = json.loads(record["answer"])
    lines = [reader.get("task", "補充證據") + "　" + "、".join((data.get("人物") or data["兩端"]))]
    lines += [f'行 {x["verse"]}　{x["parent"]} → {x["child"]}' for x in reader["links"]]
    lines += ["", "以下行號為本次閱讀的資料編號，經節出處另見原文。"]
    lines += [f'行 {i}　{text}' for i,text in (data.get("經節") or data["原文"])]
    return "　".join(label), "\n".join(lines)


def main():
    paths = PREV.parent/"2026-12-19_kin_paths"
    old = votes(prev.PREV) | votes(prev.HERE) | votes(PREV.parent/"2026-12-19_semantic") | grades()
    reviews = [old, votes(paths), votes(paths/"series"), votes(paths/"final"), votes(PREV), votes(HERE)]
    refs = Verses()
    scores = {(x["qid"],x["arm"]): x for x in csvrows(HERE/"results.csv")}
    titles = dict(B="保留題 B", Q="開發 Q", J="開發 J", N="開發 N", S="開發 S", V3="複雜題 V3",
                  P="先導 P", H="家系 H", W="家系 W", T="王室 T", F="特定題型 F", R="指定章節 R")
    groups = {g:{} for g in titles}
    answers = {}
    for panel in ("dev", "B"):
        for k, _, (q,ref), a,b in pairs(panel):
            data = dict(q=q,ref=ref,arms={})
            for name,row in (("old",a), ("new",b)):
                entry = scores[k,name]
                code, grade = entry["id"],entry["grade"]
                assert sha(row["answer"])==entry["answer_sha"]
                votes_for = [d[code] for d in reviews if code in d]
                assert votes_for and votes_for[0][0]==grade, (k,grade,votes_for)
                reasons = [f"{i}　{note}" for i,note in votes_for]
                answers[code] = [row["answer"],reasons,refs.find(row["answer"])]
                sources = "|".join(s["id"] for s in row["sources"])
                evidence = "|".join(row.get("aux_card",{}).get("evidence",[]))
                label, extra = explain(row,entry)
                data["arms"][name] = [code,grade[0],grade[1],"",sources,evidence,label,"","",entry["cluster"],extra]
            groups[scores[k,"new"]["group"]][k]=data
    modes = {g:[f"{t} · {len(groups[g])} 題","old","new"] for g,t in titles.items()}
    page = PAGE[:PAGE.index("const modes=")]+"const modes="+json.dumps(modes,ensure_ascii=False)+";\n"
    page += 'const labels={old:"第五輪基準",new:"先核對路徑再補足關係"};\n'+PAGE[PAGE.index("function options"):]
    page = page.replace("GraphRAG 補測","GraphRAG 親屬路徑與補證").replace("召回提高仍錯","回答有變動")
    page = page.replace("讀題達上限","曾呼叫抽取模型").replace("length:l[7]||r[7]","length:l[10]||r[10]")
    page = page.replace("miss:+r[3]>+l[3]&&r[1]==='0'","miss:l[0]!==r[0]")
    page = page.replace("detail(out,'節引原文'", "detail(out,'模型提出的關係和輸入原文',x.arms[arm][10]);detail(out,'節引原文'")
    page = page.replace('<option value="length">', '<option value="direct">程式直答</option><option value="bridge">模型補足</option><option value="length">')
    page = page.replace("miss:l[0]!==r[0]", "miss:l[0]!==r[0],direct:r[6].includes('direct'),bridge:r[6].includes('bridge')")
    raw = json.dumps([groups,answers],ensure_ascii=False,separators=(",",":")).replace("<",chr(92)+"u003c")
    (OUT/"review.html").write_text(page.replace("/*INPUT*/",raw))
    print(sum(map(len,groups.values())), "questions,", len(answers), "distinct answers")


if __name__=="__main__":
    main()
