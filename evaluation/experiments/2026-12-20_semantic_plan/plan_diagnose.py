"""Summarise required slots and coverage after both arms have completed."""
import json
import re
from plan_review import HERE, OUT, pairs, Verses
from metrics import metadata
from score import write


def plain(text):
    return re.sub("[^一-鿿0-9]", "", text)


def main():
    grid = Verses()
    readings, checks = [], []
    for part in ("dev","M","MZ"):
        coverage = []
        for k, item, _, a,b in pairs(part):
            trace = b["retrieval_stats"].get("semantic_plan", {})
            status = trace.get("status", "bypass")
            if part != "dev" and trace.get("called"):
                readings.append(dict(qid=k, question=b["question"], **{
                    name: trace.get(name) for name in ("tasks","subject","target","order","event")
                }))
            for pos, req in enumerate(trace.get("parts", []), 1):
                checks.append(dict(qid=k, panel=part, ordinal=pos, kind=req["kind"], subject=req["subject"],
                                   state=req["state"], status=status, units="|".join(req["units"])))
            if part!="dev":
                units = item["units"]
                missing = [u for u in units if not any(
                    plain(grid.text[u.split("-")[0]]) in plain(s["context"])
                    for s in b["sources"] if s["start_key"].split(".")[0]==u.split(".")[0])]
                coverage.append(dict(qid=k,panel=part,cluster=item["group"],eligible=item["eligible"],route=metadata(b)[2],
                                     status=status,units=len(units),hits=len(units)-len(missing),
                                     missing="|".join(missing)))
        if coverage:
            write(HERE/f"coverage_{part}.csv",coverage)
            print(part, sum(r["hits"]==r["units"] for r in coverage), "fully covered")
    write(HERE/"checks.csv",checks)
    (OUT/"readings.json").write_text(json.dumps(readings, ensure_ascii=False, indent=2))
    print(len(checks), "items")


if __name__=="__main__":
    main()
