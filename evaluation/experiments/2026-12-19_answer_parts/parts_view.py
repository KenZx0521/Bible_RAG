"""Regenerate the private side-by-side reviewer with the verification outcome and witnesses."""
import json

from parts_review import HERE, OUT, PREV, prev, pairs, csvrows, read, sha, Verses
from metrics import votes
from viewer import PAGE
from chapter_score import grades


STATUS = {"bypass":"未啟用或前段已處理", "unchecked":"無法檢查", "unresolved":"無法全部核實",
          "kept":"維持原答", "corrected":"逐項改答"}
STATE = {"missing":"未找到符合的說法", "conflict":"偵測到矛盾", "matched":"找到相符說法", "unresolved":"缺乏證明"}
KINDS = {"identity":"人物","father":"父親","affinity":"稱謂","age":"長幼","distance":"代數",
         "intermediate":"中間人","quantity":"數量","time":"時間","place":"地點","relation":"關係",
         "father_in_law":"岳父","spouse":"配偶","other":"其他"}


def explain(row, entry):
    trace=row["retrieval_stats"].get("answer_parts", {})
    label=[entry["route"], entry["method"], entry["proof"], f'模型呼叫 {entry["calls"]} 次']
    if entry["arm"]=="new":
        label.append(STATUS[entry["status"]])
    lines=[]
    for i,part in enumerate(trace.get("parts",[]),1):
        lines.append(f'{i}　{KINDS[part["kind"]]}　{part["subject"]}　{STATE[part["state"]]}')
        if part["units"]:
            lines.append(part["conclusion"] + "　" + "、".join(part["units"]))
    return "　".join(label), "\n".join(lines)


def main():
    paths = PREV.parent/"2026-12-19_kin_paths"
    old = votes(prev.PREV) | votes(prev.HERE) | votes(PREV.parent/"2026-12-19_semantic") | grades()
    reviews = [old, votes(paths), votes(paths/"series"), votes(paths/"final"), votes(PREV.parent/'2026-12-19_kin_extract'), votes(PREV.parent/'2026-12-19_kin_bridge'), votes(PREV), votes(HERE)]
    refs = Verses()
    scores = {(x["qid"],x["arm"]): x for x in csvrows(HERE/"results.csv")}
    titles = dict(C="保留題 C", A="開發 A", D="開發 D", B="開發 B", Q="開發 Q", J="開發 J", N="開發 N", S="開發 S", V3="複雜題 V3",
                  P="先導 P", H="家系 H", W="家系 W", T="王室 T", F="特定題型 F", R="指定章節 R")
    groups = {g:{} for g in titles}
    answers = {}
    for panel in ("dev", "C"):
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
    page += 'const labels={old:"第七輪基準",new:"子問題逐項驗證"};\n'+PAGE[PAGE.index("function options"):]
    page = page.replace("GraphRAG 補測","GraphRAG 子問題逐項驗證").replace("召回提高仍錯","回答有變動")
    page = page.replace("讀題達上限","有子問紀錄").replace("length:l[7]||r[7]","length:l[10]||r[10]")
    page = page.replace("miss:+r[3]>+l[3]&&r[1]==='0'","miss:l[0]!==r[0]")
    page = page.replace("detail(out,'節引原文'", "detail(out,'初稿逐項核對',x.arms[arm][10]);detail(out,'節引原文'")
    page = page.replace('<option value="length">', '<option value="direct">無法全部核實</option><option value="bridge">維持原答</option><option value="length">')
    page = page.replace("miss:l[0]!==r[0]", "miss:l[0]!==r[0],direct:r[6].includes('無法全部核實'),bridge:r[6].includes('維持原答')")
    raw = json.dumps([groups,answers],ensure_ascii=False,separators=(",",":")).replace("<",chr(92)+"u003c")
    (OUT/"review.html").write_text(page.replace("/*INPUT*/",raw))
    print(sum(map(len,groups.values())), "questions,", len(answers), "distinct answers")


if __name__=="__main__":
    main()
