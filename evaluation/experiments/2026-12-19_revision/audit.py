"""Consistency checks for the portable report, plus optional comparisons to local originals."""
from collections import Counter
import sys
from blind import read, OUT, HERE, csvrows, lines, EXP, sha, history
from score import consensus, reviews, SETS, write


def grades():
    whole = consensus()
    for name in ("pilot","kin","main_a","main_b","other_a","other_b"):
        new = reviews(name)
        assert not whole.keys() & new.keys()
        whole.update(new)
    return whole


def graph_audit(local):
    decisions = {}
    for line in (HERE / "review_edge.tsv").read_text().splitlines():
        key, code, _ = line.split(maxsplit=2)
        assert key not in decisions and code in ("Y","N","U")
        decisions[key] = code
    if local:
        rows = read(OUT / "edge/key.json")
        write(HERE / "edges.csv", [dict(**{k:v for k,v in r.items() if k!="units"},
                                        units="|".join(r["units"]), verdict=decisions[r["id"]]) for r in rows])
    edges = csvrows(HERE / "edges.csv")
    assert {r["id"] for r in edges}==decisions.keys()
    assert Counter(r["group"] for r in edges)==dict(new=27, old=13, stable=27, merged=4, separate=24)
    assert all(decisions[r["id"]]==r["verdict"] for r in edges)
    for group in ("new","old","stable","merged","separate"):
        print(group, dict(Counter(r["verdict"] for r in edges if r["group"]==group)))


def check(rows):
    lookup = {(r["run"],r["qid"],r["arm"],r["round"]):r for r in rows}
    assert Counter(r["run"] for r in rows) == SETS
    assert len(lookup)==len(rows)
    scores=grades()
    panels = {k:reviews(k) for k in ("A","B","decision")}
    assert set(scores)=={r["id"] for r in rows}
    meta={(r["run"],r["qid"],r["arm"]):r for r in csvrows(HERE / "recall.csv")}
    assert len(meta)==154*9
    hashes={}
    for r in rows:
        a,k,i=r["arm"],r["qid"],r["round"]
        assert r["right"]+r["cite"]==scores[r["id"]]
        assert hashes.setdefault(r["id"],(k,r["answer_sha256"]))==(k,r["answer_sha256"])
        for panel, votes in panels.items():
            col = "review_"+panel if panel!="decision" else panel
            assert r[col]==votes.get(r["id"],"")
        if r["run"]=="archive":
            continue
        if r["run"] in ("cards","graphs"):
            assert r["initial"]==meta["v3",k,"D1"]["initial"]
            if a=="sources":
                assert not r["supplement"]
            if a in ("verses","relations","conclusion"):
                assert r["supplement"]==lookup["cards",k,"verses",i]["supplement"]
        keys=r["prompt_keys"].split("|") if r["prompt_keys"] else []
        assert len(keys)==int(r["calls"]) and all(len(h)==64 for h in keys)
        if r["run"] in ("v3","components"):
            m=meta[r["run"],k,a]
            assert all(r[f]==m[f] for f in ("steps","all_hit","cluster","initial"))
            assert float(r["steps"])==m["hits"].count("1")/len(m["hits"])
            assert int(r["all_hit"])==int("0" not in m["hits"])
            assert len(m["initial"].split("|"))==int(m["segments"])
            if a=="D1":
                assert r["id"]==lookup["v3",k,a,i]["id"]
        if r["run"]=="cards" and a=="conclusion":
            if not int(r["has_card"]):
                assert all(lookup["cards",k,t,i]["id"]==r["id"] for t in ("sources","verses","relations"))
            if not int(r["derived"]):
                assert r["id"]==lookup["cards",k,"relations",i]["id"]
    for r in csvrows(EXP / "baseline.csv"):
        for a in ("plain","evidence","linked","checked","quotes","steps","full","event"):
            for i in ("1","2"):
                assert r[f"{a}_{i}"]==lookup["archive",r["qid"],a,i]["original"]
    print(len(lookup), "rows", len(scores), "unique judgments")


def check_local(rows):
    frozen={(r["qid"],r["arm"],str(r["round"])):sha(r["answer"]) for r in history()}
    for row in rows:
        if row["run"]=="archive":
            assert row["answer_sha256"]==frozen[row["qid"],row["arm"],row["round"]]
    for name in ("v3","pilot","cards","graphs","components"):
        directory=OUT / name
        folders=[directory/"extra"] if name=="components" else [directory]
        if name=="pilot":
            folders.append(directory/"extra")
        calls=[r for d in folders for r in lines(d/"calls.jsonl")]
        assert len(calls)==len({r["key"] for r in calls})
        print(name, len(calls), dict(Counter((r["stage"],r["finish"]) for r in calls)),
              "input and output", *(sum(r["usage"][field] for r in calls)
                                     for field in ("prompt_tokens","completion_tokens")))


if __name__=="__main__":
    assert __debug__
    local="--local" in sys.argv
    rows=csvrows(HERE/"scores.csv")
    check(rows)
    if local:
        check_local(rows)
    graph_audit(local)
