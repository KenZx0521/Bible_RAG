"""Post-hoc component probe. Only replace the reader's proposal, leaving all verification in place."""
import asyncio
from collections import defaultdict
import json
import os
from pathlib import Path
import re
from unittest.mock import patch

from extract_review import HERE, OUT, read, sha, Verses
from ragcommon import routing
from score import write
from utils.kg import kin_extract as solver


def shortest(question, names, passages, edges):
    """Use a unique shortest undirected path, retaining the actual direction of each edge."""
    units = sorted({e.unit for e in edges}, key=solver.kin_paths._key)
    numbering = dict(zip(units, sorted(passages), strict=True))
    adjacency = defaultdict(list)
    for e in edges:
        adjacency[e.source].append((e.target, e))
        adjacency[e.target].append((e.source, e))
    start, end = names
    frontier = [(start, (), {start})]
    for _ in range(6):
        frontier = [(y, (*path, edge), visited | {y}) for x,path,visited in frontier
                    for y,edge in adjacency[x] if y not in visited]
        paths = [path for y,path,_ in frontier if y == end]
        if paths:
            if len(paths) != 1:
                return None
            task = solver._ask(re.sub(r"《[^》]+》"," ",question))
            return solver.Reading(task=task, first=start, second=end, links=[
                solver.Link(verse=numbering[e.unit], parent=e.source, child=e.target) for e in paths[0]
            ])


def recover(row):
    sources = []
    for s in row["sources"]:
        content = re.sub(r"(?m)^【[^】\n]+ [0-9]+:([0-9]+(?:-[0-9]+)?)】",r"**\1** ",s["context"].partition("\n")[2])
        sources.append(dict(content=content, start_key=s["start_key"]))
    chapter = None
    if row["retrieval_stats"]["route_used"]=="R2":
        chapter = solver.kin_paths._key(sources[0]["start_key"])[:2]
    return sources,chapter


async def compare(row, lex, grid):
    evidence = []
    record = read(OUT/"cache"/(row["extraction"]+".json"))
    data = json.loads(record["params"]["messages"][1]["content"])
    sources,chapter = recover(row)
    original = row["retrieval_stats"]["kin_extraction"]
    async def replay(program):
        async def proposal(question,names,passages,candidates):
            assert data == {"問題":question, "人物":names,"經節":[[k,v] for k,v in passages.items()]},row["qid"]
            if program:
                return shortest(question,names,passages,candidates)
            return solver.Reading.model_validate_json(record["answer"])
        audit = {}
        with patch.object(solver,"_read",proposal):
            result = await solver.prove(row["question"],sources,lex,chapter=chapter,audit=audit)
        assert audit["called"], (row["qid"],audit)
        if not program:
            assert audit==original, (row["qid"],audit,original)
        if program and result:
            evidence.extend(result.card.evidence)
            for unit in evidence:
                literal = " ".join(grid.text[unit.split("-")[0]].split())
                assert "「"+literal+"」" in result.card.text
                assert any(literal in " ".join(x["context"].split()) for x in row["sources"])
        return result.card.text if result else ""

    old,new = await replay(False), await replay(True)
    if old:
        assert old == row["aux_card"]["text"]
    if new and new!=old:
        print(row["qid"], row["question"],new.splitlines()[-1])
    return dict(qid=row["qid"],model=int(bool(old)),program=int(bool(new)),same=int(old==new),
                program_units="|".join(evidence), model_card_sha=sha(old) if old else "",program_card_sha=sha(new) if new else "")


async def main():
    lex = routing.parse_lexicon(read(Path(os.environ["CONTRACTS_ROOT"])/"b20261218_cea0f690/routing_lexicon.json"))
    grid = Verses()
    results=[]
    for p in sorted((OUT/"candidate").glob("*.json")):
        row = read(p)
        if "extraction" in row:
            results.append(await compare(row,lex,grid))
    write(HERE/"reader_probe.csv",results)


if __name__ == "__main__":
    asyncio.run(main())
