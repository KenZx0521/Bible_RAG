"""Regenerate the private side-by-side reviewer with the verification outcome and witnesses."""
import json

from verify_review import HERE, OUT, PREV, prev, pairs, csvrows, read, sha, Verses
from metrics import votes
from viewer import PAGE
from chapter_score import grades


STATUS = {
    "bypass": "未進入答案驗證", "unchanged": "維持原答", "path": "依經文計算代數",
    "children": "分節核對親子方向", "name": "核對人名", "citation": "更正引用",
    "regenerated": "補答通過核對", "abstain": "未提出修正", "rejected": "補答未通過核對",
    "unavailable": "模型無可用輸出",
}


def explain(row, entry):
    trace = row["retrieval_stats"].get("answer_verification", {})
    label = [entry["route"], entry["method"], entry["proof"], f'模型呼叫 {entry["calls"]} 次']
    label.append(STATUS[entry["status"]])
    if trace.get("units"):
        label.append("、".join(trace["units"]))
    if not trace.get("called"):
        return "　".join(label), ""
    record = read(OUT/"cache"/(row["calls"][-1]+".json"))
    msg = json.loads(record["params"]["messages"][-1]["content"])
    extra = ["補答模型的原始提議，含未採用內容", record["answer"], "", "下列編號是模型輸入行號"]
    extra.extend(f"行 {n}　{text}" for n,text in msg["經文"])
    return "　".join(label), "\n".join(extra)


def main():
    paths = PREV.parent/"2026-12-19_kin_paths"
    old = votes(prev.PREV) | votes(prev.HERE) | votes(PREV.parent/"2026-12-19_semantic") | grades()
    reviews = [old, votes(paths), votes(paths/"series"), votes(paths/"final"), votes(PREV.parent/'2026-12-19_kin_extract'), votes(PREV), votes(HERE)]
    refs = Verses()
    scores = {(x["qid"],x["arm"]): x for x in csvrows(HERE/"results.csv")}
    titles = dict(A="保留題 A", D="追加診斷 D", B="開發 B", Q="開發 Q", J="開發 J", N="開發 N", S="開發 S", V3="複雜題 V3",
                  P="先導 P", H="家系 H", W="家系 W", T="王室 T", F="特定題型 F", R="指定章節 R")
    groups = {g:{} for g in titles}
    answers = {}
    for panel in ("dev", "A", "D"):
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
    page += 'const labels={old:"第六輪基準",new:"生成後驗證"};\n'+PAGE[PAGE.index("function options"):]
    page = page.replace("GraphRAG 補測","GraphRAG 生成後驗證").replace("召回提高仍錯","回答有變動")
    page = page.replace("讀題達上限","曾呼叫補答模型").replace("length:l[7]||r[7]","length:l[10]||r[10]")
    page = page.replace("miss:+r[3]>+l[3]&&r[1]==='0'","miss:l[0]!==r[0]")
    page = page.replace("detail(out,'節引原文'", "detail(out,'補答提議與輸入原文',x.arms[arm][10]);detail(out,'節引原文'")
    page = page.replace('<option value="length">', '<option value="direct">改正引用</option><option value="bridge">採用補答</option><option value="length">')
    page = page.replace("miss:l[0]!==r[0]", "miss:l[0]!==r[0],direct:r[6].includes('更正引用'),bridge:r[6].includes('補答通過核對')")
    raw = json.dumps([groups,answers],ensure_ascii=False,separators=(",",":")).replace("<",chr(92)+"u003c")
    (OUT/"review.html").write_text(page.replace("/*INPUT*/",raw))
    print(sum(map(len,groups.values())), "questions,", len(answers), "distinct answers")


if __name__=="__main__":
    main()
