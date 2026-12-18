"""Screen the frozen R3 pairs, then run the full query endpoint for every computed proof."""

import asyncio
import json
from collections import Counter
from unittest.mock import patch

import answers
import collect
import pairs
import verify
from database import postgres
from models.request import QueryRequest
from routers.query import rag_query
from serving import context, graph, startup
from utils.kg import kin_calc
from utils.llm import get_llm_client


# These checks catch a wrong generation, swapped people or a lost witness.
# They only cover the development cases, not the quality of other answers.
FAMILY = {
    "V3_KIN_A01": ("革舜和以利以謝兩兄弟都是以利亞撒的堂兄弟。", {"exo.18.3", "exo.18.4", "1ch.23.15", "num.3.4"}),
    "V3_KIN_A13": ("亞倫是約拿單的伯祖父。", {"jdg.17.12", "jdg.18.27", "jdg.18.30", "exo.7.1"}),
    "V3_KIN_A18": ("俄陀聶和以路是堂兄弟。", {"jdg.3.9", "jos.15.13", "1ch.4.15"}),
    "N_KIN_12": ("路加福音的家譜經由拿單接到大衛。拿單和所羅門是同父同母的兄弟。", {"luk.3.31", "1ch.3.5"}),
}


def check_family(rows):
    computed = {(r["qid"], r["person_pair"]): r for r in rows}
    for qid, (answer, refs) in FAMILY.items():
        for enabled in (False, True):
            if qid == "V3_KIN_A13" and not enabled:
                assert (qid, enabled) not in computed
                continue
            row = computed[qid, enabled]
            assert row["answer"].endswith(answer) and refs <= set(row["evidence"]), row
    previous = answers.OUT / "kin_calculation.json"
    if previous.exists():
        for old in json.loads(previous.read_text())["rows"]:
            new = computed[old["qid"], old["person_pair"]]
            assert new["answer"].splitlines()[-1] == old["answer"].splitlines()[-1]
            assert new["evidence"] == old["evidence"] and new["ids"] == old["ids"]


async def screen(active):
    audit = json.loads((answers.OUT / "audit.json").read_text())
    counts, cases = Counter(), []
    for _, question, row in answers.rows():
        for key, strategies in (("before", pairs.DEFAULT), ("after", pairs.TRIAL)):
            qid = row["qid"]
            if audit[qid][key]["card"] not in (None, "kin"):
                counts["other_card"] += 1
                continue
            if kin_calc.parse_question(question, active.lexicon) is None:
                counts["other_question"] += 1
                continue
            sources = row[key]
            passages = [s["id"] for s in sources if s["kind"] == "passage"]
            chunks = [s["id"] for s in sources if s["kind"] == "chunk"]
            held = await postgres.fetch_sources(passages, chunks)
            results = [held[s["id"]] for s in sources]
            proof = await kin_calc.calculate(question, results, {"graph_strategies": strategies}, active)
            assert proof and proof.skip_reason in (None, "unverified"), (qid, key, proof)
            counts[proof.skip_reason or "computed"] += 1
            if proof.text:
                cases.append((qid, question, key, strategies, [s["id"] for s in sources], proof))
    assert sum(counts.values()) == 338
    print("Screen", counts)
    return counts, cases


async def replay(qid, question, key, strategies, expected, proof):
    client = get_llm_client()
    drafts, chat = [], client.chat_json

    async def observe(**kwargs):
        result = await chat(**kwargs)
        drafts.append(result)
        return result

    with patch.object(client, "chat_json", observe):
        result = await rag_query(QueryRequest(question=question, top_k=5, graph_strategies=strategies,
                                              fusion_alpha=0.3, use_graph=True, use_keyword_slot=True,
                                              use_r3_evidence=True, include_context=True))
    stats = result.retrieval_stats
    assert stats.route_used == "R3" and stats.r3_evidence_used and not stats.strategy_errors
    assert [s.id for s in result.sources] == expected
    assert result.aux_card.seed_source == "calculated" and result.aux_card.text == proof.text
    assert len(drafts) == 1 and drafts[0].strip()
    facts = proof.text.splitlines()
    *body, final = [s for s in result.answer.splitlines() if s.strip()]
    assert final == facts[-1] and sorted(body) == sorted(facts[:-1])
    assert any(op.op == "kin_calculation" and op.injected == "prompt" for op in result.graph_trace)
    draft = json.loads(drafts[0])["order"]
    accepted = all(type(i) is int for i in draft) and sorted(draft) == list(range(1, len(facts)))
    assert body == ([facts[i - 1] for i in draft] if accepted else facts[:-1])
    print(qid, key, final, "model order", draft, "accepted", accepted)
    return dict(qid=qid, person_pair=key == "after", ids=expected, answer=result.answer,
                evidence=result.aux_card.evidence, hops=proof.hops, reads=stats.kin_calculation["n_cypher"],
                model_order_accepted=accepted, order=draft)


async def main():
    cfg = collect.settings
    meta = json.loads((verify.BASE / "run.json").read_text())
    assert cfg.rag_env == "staging" and cfg.rag_build_id == meta["build"]
    assert cfg.llm_provider == "vllm" and cfg.vllm_base_url + "/v1" == answers.generate.URL
    assert cfg.vllm_model == answers.generate.MODEL and cfg.rag_gen_card and cfg.rag_regnal_card
    assert all(getattr(cfg, k) == v for k, v in meta["config"].items())
    collect.embedder.init_model()
    collect.reranker.init_reranker()
    fp = dict(bge_m3=collect.embedder.get_fingerprint(), reranker=collect.reranker.get_fingerprint())
    assert fp == meta["encoders"]
    try:
        await startup.run(fp)
        active = pairs.candidate(context.active())
        context.install(active, context.handshake())
        assert (await graph.usable()).ready
        counts, cases = await screen(active)
        rows = [await replay(*case) for case in cases]
        check_family(rows)
        answers.dump(answers.OUT / "kin_family.json", dict(screen=counts, rows=rows, model=cfg.vllm_model))
    finally:
        await startup.stop()


if __name__ == "__main__":
    asyncio.run(main())
