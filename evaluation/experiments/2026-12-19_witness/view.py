"""Build a private, offline comparison with reference text and AI grading notes."""
import json

from pack import HERE, OUT, PREV, Verses, csvrows, references, runs, sha
from metrics import votes
from viewer import PAGE


def main():
    ratings = votes(PREV) | votes(HERE)
    grid = Verses()
    refs = {}
    sources = {}
    for part in ("dev", "W", "T"):
        refs.update(references(part))
        for run, k, row, left, right in runs(part):
            sources[run,k] = left,right
    modes = {
        "V3": ["後端複雜題 · 154 題","old","new"], "P": ["開發 P · 34 題","old","new"],
        "H": ["開發 H · 35 題","old","new"], "W": ["獨立保留 W · 42 題","old","new"],
        "T": ["王室壓力測試 T · 18 題","old","new"],
        "D1V3": ["D1 複雜題 · 154 題","old","new"], "D1P": ["D1 開發 P · 34 題","old","new"]}
    groups, records = {k:{} for k in modes}, {}
    labels = {"old":"同節核對", "new":"加入家系與事件核對"}
    for r in csvrows(HERE/"results.csv"):
        k, run, arm, key = r["qid"], r["run"], r["arm"], r["id"]
        path = sources[run,k][int(arm=="new")] / (k+".json")
        obj = json.loads(path.read_text())
        text = obj["answer"]
        grade, why = ratings[key]
        assert grade == r["grade"] and sha(text) == r["answer_sha"]
        records[key] = [text,[why],grid.find(text)]
        group = ("D1" if run == "D1" else "") + ("V3" if k.startswith("V3_") else k[0])
        q, ref = refs[k]
        entry = groups[group].setdefault(k, dict(q=q,ref=ref,arms={}))
        initial = obj["ids"] if run=="D1" else [s["id"] for s in obj["sources"]]
        method = r["proof"] or r["method"]
        if r["calls"]:
            method += "　呼叫 " + r["calls"] + " 次"
        prior = r["prior"] if arm=="old" and r["prior"]!=grade else ""
        entry["arms"][arm]=[key,grade[0],grade[1],"","|".join(initial),r["evidence"],
                             method,"",prior,r["cluster"]]
    assert all(set(e["arms"])=={"old","new"} for batch in groups.values() for e in batch.values())
    page = PAGE[:PAGE.index("const modes=")] + "const modes=" + json.dumps(modes,ensure_ascii=False) + ";\n"
    page += "const labels=" + json.dumps(labels,ensure_ascii=False) + ";\n" + PAGE[PAGE.index("function options"):]
    page = page.replace("GraphRAG 補測","GraphRAG 家系與事件核對").replace("召回提高仍錯","回答有變動")
    page = page.replace("讀題達上限","新版仍答錯").replace("length:l[7]||r[7]", "length:r[1]==='0'")
    page = page.replace("miss:+r[3]>+l[3]&&r[1]==='0'", "miss:l[0]!==r[0]")
    raw = json.dumps([groups,records],ensure_ascii=False,separators=(",",":")).replace("<",chr(92)+"u003c")
    (OUT/"review.html").write_text(page.replace("/*INPUT*/",raw))
    print("paired",sum(map(len,groups.values())),"distinct",len(records))


if __name__ == "__main__":
    main()
