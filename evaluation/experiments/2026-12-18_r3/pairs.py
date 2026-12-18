"""Compare the default four strategies with the same four plus R3 person_pair.

Run from the repository root with the backend interpreter. Only the local
process uses the candidate route and GEN files. No answers are generated.
"""

import argparse
import asyncio
import json
from pathlib import Path
from unittest.mock import patch

import verify
import collect
from models.request import QueryRequest
from ragcommon import routing
from routers.query import rag_query
from serving import context, graph, startup
from utils import gen_card
from utils.retrieval import person_pair

ROOT = Path("evaluation/results_route_20261218")
OUT = Path("evaluation/results_r3_pairs_20261218")
DEFAULT = ["event_registry", "graph_walk", "kin_card", "kin_read"]
TRIAL = DEFAULT + ["person_pair"]


def candidate(old):
    # Only the two rebuilt layers are needed alongside the frozen staging build.
    gen = ROOT / "layers/relations/relations@ed47c2186538"
    manifest = json.loads((gen / "layer_manifest.json").read_bytes())
    layers = manifest["depends_on"]
    assert layers == {"route": "route@d785434cacc3", "text": "text@247eafe44b02"}
    lex = ROOT / "layers/route" / layers["route"] / "routing_lexicon.json"
    files = {**manifest["files"], lex.name: collect.sha(lex)}
    assert all(collect.sha(gen / k) == files[k] for k in gen_card.FILES)
    card = gen_card.load({"layers": layers, "files": files}, {k: (gen / k).read_bytes() for k in gen_card.FILES})
    assert card is not None
    return context.make_active(old.build, routing.load_lexicon(lex), old.registry, old.regnal, card,
                               old.kg, old.keywords)


async def query(question, strategies):
    response = await rag_query(QueryRequest(question=question, top_k=5, retrieval_only=True,
                                            graph_strategies=strategies, use_graph=True,
                                            use_keyword_slot=True, fusion_alpha=0.3))
    stats = response.retrieval_stats
    assert not response.answer and not stats.strategy_errors, stats.strategy_errors
    if stats.graph_walk:
        assert not stats.graph_walk["skip_reason"], stats.graph_walk
    if stats.person_pair:
        assert stats.person_pair["n_cypher"] == 1 and not stats.person_pair["skip_reason"]
    return stats, [s.model_dump(exclude_none=True) for s in response.sources]


async def compare(group, questions, out):
    n_r3 = reads = added = changed = 0
    with (out / f"{group}.jsonl").open("w") as stream:
        for i, (qid, question) in enumerate(questions.items(), 1):
            base, before = await query(question, DEFAULT)
            trial, after = await query(question, TRIAL)
            assert trial.route_used == base.route_used and base.person_pair is None
            pair = trial.person_pair
            n_r3 += trial.route_used == "R3"
            if pair:
                assert trial.route_used == "R3"
                reads += 1
                added += bool(pair["matches"])
            if not pair or not pair["matches"]:
                assert before == after, (group, qid)
            changed += [s["id"] for s in before] != [s["id"] for s in after]
            row = dict(qid=qid, route=trial.route_used, pair=pair, before=before, after=after)
            print(json.dumps(row, ensure_ascii=False), file=stream)
            if i % 100 == 0 or i == len(questions):
                print(group, i, "R3", n_r3, "reads", reads, "new candidates", added, "changed", changed,
                      flush=True)


async def main(out):
    meta = json.loads((verify.BASE / "run.json").read_text())
    assert collect.settings.rag_env == "staging" and collect.settings.rag_build_id == meta["build"]
    assert all(getattr(collect.settings, k) == v for k, v in meta["config"].items())
    groups = verify.datasets()
    collect.embedder.init_model()
    collect.reranker.init_reranker()
    fp = dict(bge_m3=collect.embedder.get_fingerprint(), reranker=collect.reranker.get_fingerprint())
    assert fp == meta["encoders"]
    try:
        await startup.run(fp)
        old = context.active()
        assert old.build.build_id == meta["build"] and (await graph.usable()).ready
        context.install(candidate(old), context.handshake())
        out.mkdir(parents=True, exist_ok=True)
        for group, questions in groups.items():
            await compare(group, questions, out)
    finally:
        await startup.stop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uncapped", action="store_true", help="replay the initial unrestricted ranking")
    if parser.parse_args().uncapped:
        with patch.object(person_pair, "diversify", lambda ranked: ranked):
            asyncio.run(main(OUT))
    else:
        asyncio.run(main(OUT / "single"))
