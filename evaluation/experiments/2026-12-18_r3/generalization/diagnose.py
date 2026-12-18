"""Post-hoc parse and path checks on the frozen direct questions (no generation)."""
import asyncio
import json
from collections import Counter

import replay
import sample
from database import neo4j_db
from serving import context, graph, startup
from utils.kg import kin_calc, kin_descriptions, kin_people, kin_terms


async def main():
    assert sample.manifest() == json.loads((sample.HERE / "freeze.json").read_text())
    questions = json.loads((sample.HERE / "questions.json").read_text())
    meta = json.loads((replay.verify.BASE / "run.json").read_text())
    assert replay.collect.settings.rag_env == "staging"
    try:
        await startup.run(meta["encoders"])
        active = replay.pairs.candidate(context.active())
        context.install(active, context.handshake())
        assert active.build.build_id == meta["build"] and (await graph.usable()).ready
        reads = neo4j_db.Reads(active.build.build_id)
        lex = active.lexicon
        counts = Counter()
        records = {}
        for qid, q in questions.items():
            parsed = kin_calc.parse_question(q, lex)
            if not qid.endswith("a"):
                counts["parsed_" + qid[-1]] += int(parsed is not None)
                continue
            assert isinstance(parsed, kin_descriptions.Pair)
            a, b = parsed.left, parsed.right
            variants = [q, f"{b}和{a}是甚麼親屬關係？", f"{a}跟{b}之間有什麼親屬關係？", questions[qid[:-1] + "b"]]
            hits = [isinstance(kin_calc.parse_question(s, lex), kin_descriptions.Pair) for s in variants]
            for index, accepted in enumerate(hits):
                counts[f"form{index}"] += int(accepted)
            ps = await kin_people.candidates([kin_people.end_of_name(n, lex) for n in (a, b)], reads)
            row = dict(candidates=[len(ps.get(n, [])) for n in (a, b)], parsed=hits)
            if row["candidates"] == [1, 1]:
                x, y = ps[a][0], ps[b][0]
                paths = await reads("kin_path", x=x.id, y=y.id)
                row["paths"] = [[s.kind for s in kin_terms.steps_of(x.id, [e[:4] for e in p["edges"]])]
                                for p in paths]
            records[qid] = row
        sample.freeze(sample.HERE / "diagnosis.json", dict(counts=counts, direct=records))
        print(counts)
    finally:
        await startup.stop()


if __name__ == "__main__":
    asyncio.run(main())
