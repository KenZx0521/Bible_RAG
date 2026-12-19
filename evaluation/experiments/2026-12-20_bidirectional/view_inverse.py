"""Regenerate the private side-by-side reviewer with the verification outcome and witnesses."""
import json

from review_inverse import HERE, OUT, PREV, prev, pairs, csvrows, read, sha, Verses
from metrics import votes
from viewer import PAGE
from chapter_score import grades



STATUS = {"skip":"未辨認出可查的單一稱謂", "bypass":"未進入核對", "unresolved":"無法全部核實",
          "kept":"已核實並保留原答", "corrected":"依經文改答"}
LINKS = dict(child="子女",parent="父母",older="年長手足",younger="年幼手足",spouse="配偶",
             grandparent="祖父母",grandchild="孫輩")


def explain(row, entry, paired):
    trace=row["retrieval_stats"].get("bidirectional_kin", {})
    label=[entry["route"], entry["method"], entry["proof"], f'模型呼叫 {entry["calls"]} 次']
    if entry["arm"]=="new":
        label.append(STATUS[entry["status"]])
    k=entry["qid"]
    if k in paired:
        label.append("反向題 "+paired[k])
    lines=[]
    if trace.get("subject"):
        lines.append(f'從 {trace["subject"]} 的角度判斷 {trace["target"]} 的稱謂')
    if trace.get("title"):
        lines.append(trace["conclusion"] + "　" + "、".join(trace["units"]))
        for edge in trace["path"]:
            cited="、".join(dict.fromkeys([*edge["context"],edge["unit"],edge["role_unit"]]))
            lines.append(f'{edge["source"]} → {edge["target"]}　{LINKS[edge["kind"]]}　{cited}')
    return "　".join(label), "\n".join(lines)


def main():
    paths = PREV.parent/"2026-12-19_kin_paths"
    old = votes(prev.PREV) | votes(prev.HERE) | votes(PREV.parent/"2026-12-19_semantic") | grades()
    reviews = [old, votes(paths), votes(paths/"series"), votes(paths/"final"), votes(PREV.parent/'2026-12-19_kin_extract'), votes(PREV.parent/'2026-12-19_kin_bridge'), votes(PREV.parent/"2026-12-19_answer_verify"), votes(PREV.parent/"2026-12-19_answer_parts"), votes(PREV.parent/"2026-12-19_answer_roles"), votes(PREV), votes(HERE)]
    refs = Verses()
    paired = {r["forward"]:r["reverse"] for r in csvrows(HERE/"pairs.csv")}
    paired.update({v:k for k,v in paired.items()})
    assert len(paired)==48
    scores = {(x["qid"],x["arm"]): x for x in csvrows(HERE/"results.csv")}
    titles = dict(I="新題 I", IX="具名追加 IX", M="開發 M", MZ="開發 MZ", K="開發 K", L="開發 L", C="開發 C", A="開發 A", D="開發 D", B="開發 B", Q="開發 Q", J="開發 J", N="開發 N", S="開發 S", V3="複雜題 V3",
                  P="先導 P", H="家系 H", W="家系 W", T="王室 T", F="特定題型 F", R="指定章節 R")
    groups = {g:{} for g in titles}
    answers = {}
    for panel in ("dev", "I", "IX"):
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
                label, extra = explain(row,entry,paired)
                data["arms"][name] = [code,grade[0],grade[1],"",sources,evidence,label,"","",entry["cluster"],extra]
            groups[scores[k,"new"]["group"]][k]=data
    modes = {g:[f"{t} · {len(groups[g])} 題","old","new"] for g,t in titles.items()}
    page = PAGE[:PAGE.index("const modes=")]+"const modes="+json.dumps(modes,ensure_ascii=False)+";\n"
    page += 'const labels={old:"第十輪基準",new:"雙向親屬推論"};\n'+PAGE[PAGE.index("function options"):]
    page = page.replace("GraphRAG 補測","GraphRAG 雙向親屬推論").replace("召回提高仍錯","回答有變動")
    page = page.replace("讀題達上限","已辨認兩人視角").replace("length:l[7]||r[7]","length:l[10]||r[10]")
    page = page.replace("miss:+r[3]>+l[3]&&r[1]==='0'","miss:l[0]!==r[0]")
    page = page.replace("detail(out,'節引原文'", "detail(out,'稱謂方向與證據路徑',x.arms[arm][10]);detail(out,'節引原文'")
    page = page.replace('<option value="length">', '<option value="direct">無法全部核實</option><option value="bridge">已核實並保留原答</option><option value="length">')
    page = page.replace("miss:l[0]!==r[0]", "miss:l[0]!==r[0],direct:r[6].includes('無法全部核實'),bridge:r[6].includes('已核實並保留原答')")
    page = page.replace("2026.12.19","2026.12.20")
    raw = json.dumps([groups,answers],ensure_ascii=False,separators=(",",":")).replace("<",chr(92)+"u003c")
    (OUT/"review.html").write_text(page.replace("/*INPUT*/",raw))
    print(sum(map(len,groups.values())), "questions,", len(answers), "distinct answers")


if __name__=="__main__":
    main()
