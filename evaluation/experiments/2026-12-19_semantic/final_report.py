"""Only transfer scores for byte-identical answers. S stays in its own version."""
import json
import sys

from chapter_review import revised
from chapter_score import grades
from review import HERE, OUT, prev, read, sha, csvrows, Verses
from score import paired, write


def export():
    table = {(x["qid"],x["arm"]):x for x in csvrows(HERE/"chapter_results.csv")}
    old = {x["qid"]:x for x in csvrows(HERE/"results.csv") if x["arm"]=="old"}
    grid=Verses()
    citations=[]
    ratings=grades()
    data=[]
    for k, item, ref, a, b in revised():
        row=read(OUT/"final"/(k+".json"))
        initial=old.get(k,table[k,"before"])
        digest=sha(row["answer"])
        marked=table[k,"chapter"] if digest==table[k,"chapter"]["answer_sha"] else table[k,"before"]
        assert digest==marked["answer_sha"] and prev.code(k,row)==marked["id"]
        assert digest==sha(b["answer"]) or row["answer"]==a["answer"]
        if marked["id"] in ratings:
            assert marked["grade"]==ratings[marked["id"]][0]
        if not k.startswith("R"):
            folder=OUT/"base" if k[0]=="F" else prev.OUT/("candidate" if k[0] in "WT" else "local")
            orig=read(folder/(k+".json"))
        else:
            orig=a
        assert sha(orig["answer"])==initial["answer_sha"]
        assert [x["id"] for x in orig["sources"]]==[x["id"] for x in row["sources"]]
        changed=initial["answer_sha"]!=digest
        if changed:
            assert row["retrieval_stats"]["grounding"]["method"]=="semantic"
            units=row["aux_card"]["evidence"]
            assert list(grid.find(row["answer"]))==units
            for unit in units:
                normalized=" ".join(grid.text[unit].split())
                assert "「"+normalized+"」" in row["answer"]
                initial_text=any(normalized in " ".join(source["context"].split()) for source in orig["sources"])
                citations.append(dict(qid=k,unit=unit,verse_sha=sha(normalized),initial=int(initial_text)))
        data.append(dict(qid=k,group=marked["group"],cluster=marked["cluster"],kind=marked["kind"],
            eligible=marked["eligible"],old_id=initial["id"],old=initial["grade"],chapter=table[k,"chapter"]["grade"],
            final=marked["grade"],id=marked["id"],answer_sha=digest,old_calls=initial["calls"],
            calls=len(row["calls"]),changed=int(changed),reverted=int(digest!=sha(b["answer"])),
            evidence="|".join(row["aux_card"]["evidence"]) if changed else ""))
    write(HERE/"regression.csv",data)
    write(HERE/"final_citations.csv",citations)


def counts(rows):
    return dict(n=len(rows),right=sum(x["right"] for x in rows),support=sum(x["support"] for x in rows),
                E=sum(x["error"] for x in rows),calls=sum(x["requests"] for x in rows))


def calculate(rows):
    assert len(rows)==len({r["qid"] for r in rows})==323
    summary={}
    for g in ("dev","F","R"):
        subset=[r for r in rows if r["group"]==g]
        groups=[]
        for arm in ("old","final"):
            groups.append({r["qid"]:dict(cluster=r["cluster"],right=int(r[arm][0]),
                support=int(r[arm]=="1S"),error=int(r[arm][1]=="E"),
                requests=int(r["old_calls" if arm=="old" else "calls"])) for r in subset})
        old,new=groups
        changes=[r for r in subset if int(r["changed"])]
        summary[g]=dict(old=counts(old.values()),final=counts(new.values()),delta=paired(new,old),
                        changed=sorted(r["qid"] for r in changes),
                        reverted=sorted(r["qid"] for r in subset if int(r["reverted"])),
                        added_right=sum(int(r["final"][0]) for r in changes),
                        wrong_scope=sum(r["eligible"]=="neither" for r in changes))
    return summary


if __name__=="__main__":
    if "--export" in sys.argv:
        export()
    data=calculate(csvrows(HERE/"regression.csv"))
    if "--export" in sys.argv:
        (HERE/"regression.json").write_text(json.dumps(data,indent=2,ensure_ascii=False)+"\n")
    assert data==read(HERE/"regression.json")
    for g,value in data.items():
        print(g,value)
