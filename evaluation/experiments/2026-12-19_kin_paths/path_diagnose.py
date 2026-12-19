"""Post-freeze diagnostics of answer-source coverage and extracted edges (never query-time labels)."""
import os
import re
import sys
from pathlib import Path
from series_review import revision
from path_review import matched, read, Verses, HERE
from ragcommon import routing
from utils.kg import kin_paths as solver, kin_read
from score import write


def analysis(part):
    lex = routing.parse_lexicon(read(Path(os.environ["CONTRACTS_ROOT"])/"b20261218_cea0f690/routing_lexicon.json"))
    grid = Verses()
    for k,item,(q,ref),a,b in (revision(part) if part=="J" else matched(part)):
        text = re.sub("《[^》]+》","",q)
        people = solver._people(text,lex)
        verses = {}
        for s in b["sources"]:
            content = re.sub(r"(?m)^【[^】\n]+ [0-9]+:([0-9]+(?:-[0-9]+)?)】",r"**\1** ",s["context"].partition("\n")[2])
            for v in kin_read.verses_of(dict(content=content,start_key=s["start_key"])):
                verses.setdefault(v.unit, v.text)
        def plain(t):
            return re.sub("[^一-鿿0-9]", "", t)
        units = item["units"]
        hits = [any(plain(grid.text[u.split('-')[0]]) in plain(s["context"]) for s in b["sources"]
                    if s["start_key"].split(".")[0]==u.split(".")[0]) for u in units]
        selected = b["retrieval_stats"].get("grounding",{}).get("method")=="paths"
        records = list(solver._records(verses,lex))
        relevant = [e for edges in records for e in edges if e.unit in units]
        if item["eligible"]=="checked":
            print(k,[h.surface for h in people],hits,[(e.source,e.target) for e in relevant])
            if "--text" in sys.argv:
                print(" ".join(grid.text[u.split("-")[0]] for u in units))
        yield dict(qid=k,eligible=item["eligible"],selected=int(selected),units="|".join(units),
                   hits="".join(str(int(h)) for h in hits),edges=len(relevant),
                   route=b["retrieval_stats"]["route_used"])


if __name__=="__main__":
    rows=list(analysis(sys.argv[1]))
    write(HERE/("coverage_"+sys.argv[1]+".csv"),rows)
