"""Summarise required slots and coverage after both arms have completed."""
import re
from roles_review import HERE, pairs, Verses
from metrics import metadata
from score import write


def plain(text):
    return re.sub("[^一-鿿0-9]", "", text)


def main():
    grid = Verses()
    coverage, checks = [], []
    for part in ("dev","K","L"):
        for k, item, _, a,b in pairs(part):
            trace = b["retrieval_stats"].get("answer_roles", {})
            status = trace.get("status", "bypass")
            for pos, req in enumerate(trace.get("parts", []), 1):
                checks.append(dict(qid=k, panel=part, ordinal=pos, kind=req["kind"], subject=req["subject"],
                                   state=req["state"], status=status, units="|".join(req["units"])))
            if part=="K":
                units = item["units"]
                missing = [u for u in units if not any(
                    plain(grid.text[u.split("-")[0]]) in plain(s["context"])
                    for s in b["sources"] if s["start_key"].split(".")[0]==u.split(".")[0])]
                coverage.append(dict(qid=k,panel=part,cluster=item["group"],eligible=item["eligible"],route=metadata(b)[2],
                                     status=status,units=len(units),hits=len(units)-len(missing),
                                     missing="|".join(missing)))
    write(HERE/"coverage_K.csv",coverage)
    write(HERE/"checks.csv",checks)
    print(len(checks), "items,", sum(r["hits"]==r["units"] for r in coverage),"fully covered")


if __name__=="__main__":
    main()
