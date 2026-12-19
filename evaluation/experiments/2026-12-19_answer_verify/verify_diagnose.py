"""Separate retrieval coverage, attempted repairs and accepted proofs. Post-freeze only."""
from collections import Counter
import json
import re

from verify_review import HERE, OUT, pairs, read, Verses
from metrics import metadata
from score import write


def plain(text):
    return re.sub("[^一-鿿0-9]", "", text)


def main():
    grid = Verses()
    coverage, runs = [], []
    for part in ("dev","A","D"):
        for k, item, _, a,b in pairs(part):
            stats = b["retrieval_stats"]
            method, proof, route = metadata(b)
            info = stats.get("answer_verification",{})
            status = info.get("status","bypass")
            if part != "dev":
                units = item["units"]
                missing = [u for u in units if not any(
                    plain(grid.text[u.split("-")[0]]) in plain(s["context"])
                    for s in b["sources"] if s["start_key"].split(".")[0]==u.split(".")[0])]
                coverage.append(dict(qid=k,panel=part,cluster=item["group"],eligible=item["eligible"],route=route,
                                     status=status,units=len(units),hits=len(units)-len(missing),
                                     missing="|".join(missing),old=metadata(a)[0],new=method))
            if info.get("called") or info.get("units"):
                runs.append(dict(qid=k,panel=part,changed=int(a["answer"]!=b["answer"]),status=status,
                                 issues="|".join(info["issues"]),units="|".join(info["units"]),
                                 called=int(info["called"]),prompt_sha=b["calls"][-1] if info["called"] else "",
                                 old_calls=len(a["calls"]),new_calls=len(b["calls"])))
    for part in ("A","D"):
        write(HERE/f"coverage_{part}.csv",[r for r in coverage if r["panel"]==part])
    write(HERE/"contributions.csv",runs)
    for group, label in (("A","kin"),("A","fact"),("A","multi"),("D","count"),("D","multi")):
        rows = [r for r in coverage if r["panel"]==group and r["eligible"]==label]
        print(group,label, "all reference texts found",sum(r["hits"]==r["units"] for r in rows),
              "of",len(rows),Counter(r["status"] for r in rows))


if __name__ == "__main__":
    main()
