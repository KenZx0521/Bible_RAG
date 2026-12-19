"""Post-freeze measurements. Never load the annotations in the API or replay runner."""
from collections import Counter
import json
import os
from pathlib import Path
import re

from extract_review import HERE, OUT, pairs, read, csvrows, Verses
from score import write
from utils.kg import kin_extract as solver, kin_paths
from ragcommon import routing


def plain(text):
    return re.sub("[^一-鿿0-9]", "", text)


def facts(verses, lex):
    candidates = [e for u,t in verses.items() for e in solver._facts(u,t,lex)]
    candidates.extend(solver._literal_edges(verses))
    return {(e.unit,e.source,e.target) for e in candidates
            if e.relation in ("兒子","女兒","子女") and e.source != e.target}


def coverage(grid, lex):
    labels = {r["qid"]:r for r in csvrows(HERE/"reference_paths.csv")}
    for k,item,(q,_),_,b in pairs("Q"):
        assert (k in labels) == (item["eligible"] == "checked")
        trace = b["retrieval_stats"].get("kin_extraction",{})
        text = re.sub("《[^》]+》", " ", q)
        found = list(dict.fromkeys(h.surface for h in kin_paths._people(text,lex)))
        verses = {u:grid.text[u.split("-")[0]] for u in item["units"]}
        present = {u:t for u,t in verses.items() if any(plain(t) in plain(s["context"]) for s in b["sources"]
                   if s["start_key"].split(".")[0]==u.split(".")[0])}
        info = dict(qid=k,eligible=item["eligible"],route=b["retrieval_stats"]["route_used"],
                    status=trace.get("status","prior_or_route"),hits=len(present),units=len(verses),
                    names="|".join(found),subject_match="",required="",matched="",complete="")
        if k in labels:
            label = labels[k]
            if len(label["subjects"].split("|"))==2:
                info["subject_match"] = int(info["names"]==label["subjects"])
            if label["branches"]:
                wanted = set()
                for path in label["branches"].split("|"):
                    nodes=path.split(">")
                    wanted.update(zip(nodes,nodes[1:]))
                candidates={(p,c) for _,p,c in facts(present,lex)}
                info.update(required=len(wanted),matched=len(wanted & candidates),complete=int(wanted<=candidates))
        yield info


def proposals(lex):
    for p in sorted((OUT/"candidate").glob("*.json")):
        b = read(p)
        if "extraction" not in b:
            continue
        rec=read(OUT/"cache"/(b["extraction"]+".json"))
        msg=json.loads(rec["params"]["messages"][1]["content"])
        proposed=json.loads(rec["answer"])
        assert msg["問題"]==b["question"]
        links=[(str(e["verse"]), e["parent"], e["child"]) for e in proposed["links"]]
        graph=facts({str(i):t for i,t in msg["經節"]}, lex)
        valid=sum(e in graph for e in links)
        reverse=sum(e not in graph and (e[0],e[2],e[1]) in graph for e in links)
        audit=b["retrieval_stats"].get("grounding",{})
        yield dict(qid=p.stem,task=proposed["task"],rows=len(msg["經節"]),links=len(links),
                   matches=valid,reversed=reverse,duplicates=len(links)-len(set(links)),
                   used=sum(e["extracted"] for e in audit.get("edges",[])),
                   added=audit.get("inferred_links",0),status=b["retrieval_stats"]["kin_extraction"]["status"])


if __name__ == "__main__":
    lex = routing.parse_lexicon(read(Path(os.environ["CONTRACTS_ROOT"])/"b20261218_cea0f690/routing_lexicon.json"))
    rows=list(coverage(Verses(),lex))
    write(HERE/"coverage_Q.csv",rows)
    for group in ("checked","neither"):
        sub=[r for r in rows if r["eligible"]==group]
        print(group, "references all present",sum(r["units"]==r["hits"] for r in sub),
              Counter(r["status"] for r in sub))
        for key in ("subject_match","complete"):
            print(key,Counter(r[key] for r in sub))
    attempts=list(proposals(lex))
    assert len(attempts)==sum(bool(read(f).get("extraction")) for f in (OUT/"candidate").glob("*.json"))
    write(HERE/"proposals.csv",attempts)
