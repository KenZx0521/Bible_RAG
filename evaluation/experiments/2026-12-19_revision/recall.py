"""Verify paired recall from actual passages, with the paper's slot definitions."""
import csv
import sys
from blind import HERE, OUT, lines, csvrows

sys.path.insert(0,str(HERE.parent / "2026-12-06_complex_v3"))
import v3_eval as v

BUILD = "b20261103_615c1ceb"


def main():
    grid = v.load_verse_index(v.CONTRACTS / BUILD, BUILD)
    labels = {q["qid"]: q for q in v.load_questions()}
    target = HERE.parent / "2026-12-17_kg_ablation/scores.csv"
    expected = {r["qid"]:r for r in csvrows(target) if r["dataset"]=="v3"}
    files = {"v3": (OUT.parent / "results_kg_ablation_20261217/v3.jsonl", ("N","L0","D1")),
             "components": (OUT / "components/sources.jsonl", ("D0","D1","Z0","Z1","core","bm25"))}
    result = []
    for group,(path,arms) in files.items():
        rows = lines(path)
        assert len(rows) == len(labels) == len(expected) == 154
        assert {r["qid"] for r in rows} == labels.keys()
        for row in rows:
            k = row["qid"]
            for arm in arms:
                src = [row["sources"][i] for i in row["arms"][arm]["ids"]]
                h = v._hops_hit(labels[k], {"sources":src}, grid)
                x,y = sum(h)/len(h), int(all(h))
                if arm in ("N","L0","D0","D1"):
                    assert (x,y)==(float(expected[k][arm+"_x"]), int(expected[k][arm+"_y"]))
                result.append(dict(run=group,qid=k,arm=arm,cluster=expected[k]["cluster"],steps=x,all_hit=y,
                                   hits="".join(str(int(i)) for i in h),segments=len(src),
                                   initial="|".join(s["id"] for s in src)))
    with (HERE / "recall.csv").open("w") as f:
        writer = csv.DictWriter(f, result[0].keys(), lineterminator="\n")
        writer.writeheader()
        writer.writerows(result)
    for a in files["components"][1]:
        sub = [x for x in result if x["arm"]==a and x["run"]=="components"]
        print(a, len(sub), sum(x["steps"] for x in sub)/len(sub), sum(x["all_hit"] for x in sub))


if __name__ == "__main__":
    main()
