"""Separate retrieval coverage, attempted repairs and accepted proofs. Post-freeze only."""
from collections import Counter
import json
import re

from bridge_review import HERE, OUT, pairs, read, Verses
from metrics import metadata
from score import write


def plain(text):
    return re.sub("[^一-鿿0-9]", "", text)


def main():
    grid = Verses()
    coverage, runs = [], []
    for part in ("dev","B"):
        for k, item, _, a,b in pairs(part):
            stats = b["retrieval_stats"]
            method, proof, route = metadata(b)
            info = stats.get("kin_extraction",{})
            status = info.get("status","prior_or_route")
            if part == "B":
                units = item["units"]
                missing = [u for u in units if not any(
                    plain(grid.text[u.split("-")[0]]) in plain(s["context"])
                    for s in b["sources"] if s["start_key"].split(".")[0]==u.split(".")[0])]
                coverage.append(dict(qid=k,cluster=item["group"],eligible=item["eligible"],route=route,
                                     status=status,units=len(units),hits=len(units)-len(missing),
                                     missing="|".join(missing),old=metadata(a)[0],new=method))
            if "extraction" in a or "extraction" in b or status=="verified":
                edges = stats.get("grounding",{}).get("edges",[])
                token = b.get("extraction","")
                if token:
                    cached = read(OUT/"cache"/(token+".json"))
                    prompt = json.loads(cached["params"]["messages"][-1]["content"])
                    assert prompt["問題"]==b["question"] and set(prompt)=={"問題","兩端","第一組","第二組","原文"}
                    assert len(prompt["原文"])==info["verses"]
                runs.append(dict(qid=k,panel=part,changed=int(a["answer"]!=b["answer"]),
                                 status=status,method=method,proof=proof,
                                 old_read=int("extraction" in a),new_read=int(bool(token)),
                                 prompt_sha=token,rows=info.get("verses",0),proposed=info.get("links",0),
                                 model_edges=sum(e.get("extracted",False) for e in edges),
                                 proof_edges=len(edges),old_calls=len(a["calls"]),new_calls=len(b["calls"])))
    write(HERE/"coverage_B.csv",coverage)
    write(HERE/"contributions.csv",runs)
    for label in ("checked","neither"):
        rows = [r for r in coverage if r["eligible"]==label]
        print(label, "all reference texts found",sum(r["hits"]==r["units"] for r in rows),
              "of",len(rows),Counter(r["status"] for r in rows))


if __name__ == "__main__":
    main()
