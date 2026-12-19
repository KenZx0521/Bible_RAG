"""Regenerate the private side-by-side reviewer with the verification outcome and witnesses."""
import json

from plan_review import HERE, OUT, PREV, prev, pairs, csvrows, read, sha, Verses
from metrics import votes
from viewer import PAGE
from chapter_score import grades
from consistency import intent_review


STATUS = {"skip":"無需解析","unavailable":"解析服務失敗","rejected":"未通過提案檢查", "bypass":"未啟用或前段已處理", "unchecked":"無法檢查", "unresolved":"無法全部核實",
          "kept":"維持原答", "corrected":"逐項改答"}
STATE = {"missing":"未找到符合的說法", "conflict":"偵測到矛盾", "matched":"找到相符說法", "unresolved":"缺乏證明"}
KINDS = {"child":"子女","age":"長幼","middle":"中間人","title":"稱謂","other_member":"另一人","mother":"母親","reply":"回覆","unnamed":"未具名", "identity":"人物","father":"父親","affinity":"稱謂","distance":"代數",
         "intermediate":"中間人","quantity":"數量","time":"時間","place":"地點","relation":"關係",
         "father_in_law":"岳父","spouse":"配偶","other":"其他"}


def explain(row, entry, intents, paired):
    trace=row["retrieval_stats"].get("semantic_plan", {})
    label=[entry["route"], entry["method"], entry["proof"], f'模型呼叫 {entry["calls"]} 次']
    if entry["arm"]=="new":
        label.append(STATUS[entry["status"]])
    if entry["qid"] in paired:
        kind = "原題" if entry["panel"]=="MZ" else "重述"
        label.append(kind + " " + paired[entry["qid"]])
    lines=[]
    if trace.get("called"):
        tasks="、".join(KINDS[x] for x in trace.get("tasks",[])) or "解析失敗"
        order={"none":"未指定","up":"往上","down":"往下"}.get(trace.get("order"),"")
        lines.append(f'解析提案　{tasks}　{order}')
    if trace.get("tasks"):
        extra="、".join(trace.get("background",[])) or "無"
        lines.append(f'主體　{trace["subject"]}　核對對象　{trace["target"]}　背景人物　{extra}')
    if trace.get("event"):
        lines.append(f'事件　{trace["event"]}')
    if trace.get("called") and entry["qid"] in intents:
        vote, reason = intents[entry["qid"]]
        lines.append("語意盲評　" + ("通過" if vote else "未通過") + "　" + reason)
    for i,part in enumerate(trace.get("parts",[]),1):
        lines.append(f'{i}　{KINDS[part["kind"]]}　{part["subject"]}　{STATE[part["state"]]}')
        if part["units"]:
            lines.append(part["conclusion"] + "　" + "、".join(part["units"]))
    return "　".join(label), "\n".join(lines)


def main():
    paths = PREV.parent/"2026-12-19_kin_paths"
    old = votes(prev.PREV) | votes(prev.HERE) | votes(PREV.parent/"2026-12-19_semantic") | grades()
    reviews = [old, votes(paths), votes(paths/"series"), votes(paths/"final"), votes(PREV.parent/'2026-12-19_kin_extract'), votes(PREV.parent/'2026-12-19_kin_bridge'), votes(PREV.parent/"2026-12-19_answer_verify"), votes(PREV.parent/"2026-12-19_answer_parts"), votes(PREV), votes(HERE)]
    refs = Verses()
    intents = intent_review()
    paired = {r["original"]:r["variant"] for r in csvrows(HERE/"consistency.csv")}
    paired.update({v:k for k,v in paired.items()})
    assert len(paired)==24
    scores = {(x["qid"],x["arm"]): x for x in csvrows(HERE/"results.csv")}
    titles = dict(M="新題 M", MZ="親屬重述 MZ", K="開發 K", L="開發 L", C="開發 C", A="開發 A", D="開發 D", B="開發 B", Q="開發 Q", J="開發 J", N="開發 N", S="開發 S", V3="複雜題 V3",
                  P="先導 P", H="家系 H", W="家系 W", T="王室 T", F="特定題型 F", R="指定章節 R")
    groups = {g:{} for g in titles}
    answers = {}
    for panel in ("dev", "M", "MZ"):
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
                label, extra = explain(row,entry,intents,paired)
                data["arms"][name] = [code,grade[0],grade[1],"",sources,evidence,label,"","",entry["cluster"],extra]
            groups[scores[k,"new"]["group"]][k]=data
    modes = {g:[f"{t} · {len(groups[g])} 題","old","new"] for g,t in titles.items()}
    page = PAGE[:PAGE.index("const modes=")]+"const modes="+json.dumps(modes,ensure_ascii=False)+";\n"
    page += 'const labels={old:"第九輪基準",new:"語意解析與經文查證"};\n'+PAGE[PAGE.index("function options"):]
    page = page.replace("GraphRAG 補測","GraphRAG 語意解析與經文查證").replace("召回提高仍錯","回答有變動")
    page = page.replace("讀題達上限","已呼叫解析").replace("length:l[7]||r[7]","length:l[10]||r[10]")
    page = page.replace("miss:+r[3]>+l[3]&&r[1]==='0'","miss:l[0]!==r[0]")
    page = page.replace("detail(out,'節引原文'", "detail(out,'解析提案與逐項證據',x.arms[arm][10]);detail(out,'節引原文'")
    page = page.replace('<option value="length">', '<option value="direct">無法全部核實</option><option value="bridge">未通過提案檢查</option><option value="length">')
    page = page.replace("miss:l[0]!==r[0]", "miss:l[0]!==r[0],direct:r[6].includes('無法全部核實'),bridge:r[6].includes('未通過提案檢查')")
    page = page.replace("2026.12.19","2026.12.20")
    raw = json.dumps([groups,answers],ensure_ascii=False,separators=(",",":")).replace("<",chr(92)+"u003c")
    (OUT/"review.html").write_text(page.replace("/*INPUT*/",raw))
    print(sum(map(len,groups.values())), "questions,", len(answers), "distinct answers")


if __name__=="__main__":
    main()
