"""Replay the five already-judged inversions with independently supplied endpoints."""
from collections import defaultdict
import json
import os
from pathlib import Path
import re

from review_inverse import HERE, OUT, PREV, csvrows, read
from ragcommon import routing
from utils.kg import kin_paths, bidirectional
from utils import answer_parts
from score import write


def restore(src):
    raw = src["context"].partition("\n")[2]
    content = re.sub(r"(?m)^【[^】\n]+ [0-9]+:([0-9]+(?:-[0-9]+)?)】", r"**\1** ", raw)
    return dict(content=content, start_key=src["start_key"])


def main():
    build = read(OUT/"candidate.json")["build"]
    lexicon = routing.parse_lexicon(read(Path(os.environ["CONTRACTS_ROOT"])/build/"routing_lexicon.json"))
    rows = []
    units = {r["qid"]:r["units"] for r in json.loads((HERE/"holdout.md").read_text().split(chr(96)*3+"json")[1].split(chr(96)*3)[0])}
    # Diagnostic only. Pairs for which both requested people have proper names
    # in the questions, in the first question's viewpoint -> target order.
    named = {1: ("歌篾","閃"), 7: ("密迦","利百加"), 16: ("亞希瑪斯","巴實抹"),
             19: ("希幔","撒母耳"), 22: ("示法提雅","約蘭"), 25: ("西萊雅","撒督")}
    inputs = csvrows(PREV/"direction_probe.csv")
    for first, people in named.items():
        for index,(subject,target) in enumerate((people,people[::-1]),first):
            inputs.append(dict(qid=f"I{index:02d}",subject=subject,target=target,underlying_proof=""))
    for r in inputs:
        qid, subject, target = r["qid"], r["subject"], r["target"]
        b = read(OUT/"candidate"/(qid+".json"))
        trace = b["retrieval_stats"]["bidirectional_kin"]
        sources = [restore(s) for s in b["sources"]]
        groups = defaultdict(dict)
        for u,t in answer_parts._scope(b["question"], kin_paths.verses_for(sources,set(),None) or {}).items():
            groups[kin_paths._key(u)[:2]][u] = t
        def solve(group):
            proposals = set()
            family = bidirectional.Family()
            for u,text in group.items():
                family.read(u,text,lexicon)
                if "為妻" in text:
                    family.marriage_account(u,text,group,lexicon)
            for title, path, _ in family.resolve(subject,target):
                proposals.add((title,tuple(e.target for e in path)))
            return proposals
        proposals = set().union(*(solve(g) for g in groups.values()))
        matched = (subject,target)==(trace.get("subject"),trace.get("target"))
        result = next(iter(proposals))[0] if len(proposals)==1 else ""
        if matched:
            assert result==trace.get("title",""),qid
        entry = dict(qid=qid,subject=subject,target=target,old=r["underlying_proof"],
                     bound=int(matched),new=int(bool(result)),title=result,status=trace["status"])
        if qid in units:
            # Artificially narrow evidence to the author-selected verses already retrieved.
            local = {u:t for g in groups.values() for u,t in g.items() if u in units[qid]}
            limited = solve(local)
            entry.update(selected_count=len(local),reference_count=len(units[qid]),
                         limited_title=next(iter(limited))[0] if len(limited)==1 else "")
        rows.append(entry)
    assert len(rows)==17
    write(HERE/"direction_probe.csv",rows[:5])
    write(HERE/"named_endpoints_I.csv",rows[5:])


if __name__=="__main__":
    main()
