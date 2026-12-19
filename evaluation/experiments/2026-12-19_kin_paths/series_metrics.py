"""Score final paths against the original baseline. N is now exploratory. J is unseen."""
import json
import sys
from path_review import HERE, prev, matched, csvrows, read, sha, Verses
from series_review import ROOT, revision
from path_metrics import audit, compare
from metrics import votes, metadata
from score import write

FOLDER=HERE/"series"


def export():
    grid=Verses()
    marks=votes(FOLDER)
    used=set()
    prior={(r["qid"],r["arm"]):r for r in csvrows(HERE/"results.csv")}
    rows=[]
    citations=[]
    for panel in ("dev","N","J"):
        for k,item,ref,a,b in (revision(panel) if panel=="J" else matched(panel)):
            if panel!="J":
                b=read(ROOT/"candidate"/(k+".json"))
                assert a["question"]==b["question"]==ref[0]
                assert [s["id"] for s in a["sources"]]==[s["id"] for s in b["sources"]]
            citations.extend(audit(k,a,b,grid,ROOT,record_heading=True))
            for arm,row in (("old",a),("new",b)):
                uid=prev.code(k,row)
                if uid in marks:
                    used.add(uid)
                if panel!="J" and uid==prior[k,arm]["id"]:
                    assert sha(row["answer"])==prior[k,arm]["answer_sha"]
                    grade=prior[k,arm]["grade"]
                    if uid in marks and grade!=marks[uid][0]:
                        print("Previous grade retained",k,grade,marks[uid])
                else:
                    grade=marks[uid][0]
                method,kind,route=metadata(row)
                rows.append(dict(qid=k,panel=panel,group="V3" if k.startswith("V3") else k[0],
                    cluster=item["cluster"],eligible=item["eligible"],kind=item.get("kind",""),arm=arm,
                    id=uid,answer_sha=sha(row["answer"]),grade=grade,calls=len(row["calls"]),
                    method=method,proof=kind,route=route,event_choice=int("event_choice" in row)))
    assert used==marks.keys()
    write(FOLDER/"results.csv",rows)
    write(FOLDER/"citations.csv",citations)


def verify():
    panel_sizes={"dev":365,"N":42,"J":24}
    prior={(r["qid"],r["arm"]):r for r in csvrows(HERE/"results.csv")}
    marks=votes(FOLDER)
    rows=csvrows(FOLDER/"results.csv")
    for r in rows:
        key=(r["qid"],r["arm"])
        if key in prior and prior[key]["answer_sha"]==r["answer_sha"]:
            assert r["grade"]==prior[key]["grade"] and r["id"]==prior[key]["id"]
        else:
            assert r["grade"]==marks[r["id"]][0]
    report={}
    for part,size in panel_sizes.items():
        sub=[r for r in rows if r["panel"]==part]
        assert len(sub)==size*2
        field="group" if part=="dev" else "eligible"
        report[part]={"all":compare(sub)}
        for t in sorted({r[field] for r in sub}):
            report[part][t]=compare([r for r in sub if r[field]==t])
    citations=csvrows(FOLDER/"citations.csv")
    assert {r["qid"] for r in rows if r["method"]=="paths"}=={r["qid"] for r in citations}
    return report


if __name__=="__main__":
    if "--export" in sys.argv:
        export()
    report=verify()
    if "--export" in sys.argv:
        (FOLDER/"report.json").write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
    assert report==read(FOLDER/"report.json")
    for p,value in report.items():
        print(p, value["all"])
