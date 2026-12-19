"""Post-freeze attribution of skips on S, using archived answer contexts."""
from collections import Counter
from itertools import chain
import os
from pathlib import Path
import re

from review import HERE, Verses, read, pairs
from ragcommon import routing
from utils.kg import kin_semantic as rule, kin_read
from utils.retrieval import graph_stage
from score import write


def plain(s):
    return re.sub(r"[^一-鿿0-9]", "", s)


def classify(row, lex):
    stats, q = row["retrieval_stats"],row["question"]
    if stats["route_used"] not in graph_stage.ROUTES or "kin_card" not in stats["graph_strategies"]:
        return "route"
    if stats.get("grounding") or stats.get("kin_calculation",{}).get("text"):
        return "earlier"
    if not rule._CUE.search(q) or rule._OTHER.search(q):
        return "question"
    books = set(re.findall(r"《([^》]+)》",q))
    verses = {}
    for source in row["sources"]:
        raw = source["context"].partition("\n")[2]
        content = re.sub(r"(?m)^【[^】\n]+ [0-9]+:([0-9]+(?:-[0-9]+)?)】",r"**\1** ",raw)
        for v in kin_read.verses_of(dict(content=content,start_key=source["start_key"])):
            if not books or {rule.verse_ref(v.unit).split()[0]}==books:
                if verses.setdefault(v.unit,v.text)!=v.text:
                    return "conflict"
    if not verses:
        return "empty"
    if "王" in q and rule._GRANDMOTHER.search(q):
        return "royal"
    candidates = {p.answer:p for fn in (rule._ranked,rule._genealogy,rule._lineage,rule._relationships)
                  for p in fn(q,verses,lex)}
    proposals = [p for p in candidates.values() if p.kind in ("rank","generations","lineage","uncle")]
    proposals = proposals or list(candidates.values())
    if not proposals:
        return "no_candidate"
    if len(proposals)>1:
        return "ambiguous"
    return "reader" if rule._covers(q,proposals[0],lex) else "incomplete"


if __name__=="__main__":
    lex = routing.parse_lexicon(read(Path(os.environ["CONTRACTS_ROOT"])/"b20261218_cea0f690/routing_lexicon.json"))
    grid = Verses()
    results = []
    for k,item,_,a,b in chain(pairs("S"), pairs("F")):
        hits = []
        for u in item["units"]:
            sources = [plain(s["context"]) for s in b["sources"] if s["start_key"].split(".")[0]==u.split(".")[0]]
            hits.append(any(plain(grid.text[u.split("-")[0]]) in s for s in sources))
        stage = classify(a,lex)
        assert (b["selection"]!="skip") == (stage=="reader"), k
        results.append(dict(qid=k,eligible=item["eligible"],route=b["retrieval_stats"]["route_used"],
                            stage=stage,units="|".join(item["units"]),hits="".join(str(int(i)) for i in hits)))
    print(Counter((r["qid"][0],r["eligible"],r["stage"],"0" not in r["hits"]) for r in results))
    write(HERE/"diagnosis.csv",results)
