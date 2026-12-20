"""
Main RAG query endpoint.
"""

import logging
from dataclasses import replace

from fastapi import APIRouter

from ragcommon.regnal import KINGDOM_NAMES

from config import settings
from models.request import QueryRequest
from models.response import AuxCard, QueryResponse, Source, IntentInfo, RetrievalStats
from serving import context
from utils import answer_parts, answer_roles, answer_verify, evidence_review, gen_card, graph_trace, grounding, semantic_plan
from utils.citations import fix_block_chapters
from utils.intent_classifier import classify_intent
from utils.kg import bidirectional, kin_calc, kin_card
from utils.kg.kin_card import KinCard
from utils.regnal.card import Card, chronology_card
from utils.regnal.trigger import trigger as regnal_trigger
from utils.retrieval import graph_stage, keyword_slot
from utils.retrieval.router import retrieve_and_rerank
from utils.generator import build_context, build_context_blocks, generate_answer, present_proof

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1", tags=["query"])

SOURCE_FIELDS = ("kind", "start_key", "end_key", "passage_id")


def _source(r: dict, block: str | None, build_id: str) -> Source:
    fused = r.get("fused_score")
    return Source(
        id=r["id"], book=r.get("book_name", ""), chapter=r.get("chapter_num"),
        title=r.get("title", ""), verse_range=r.get("verse_range", ""),
        score=fused if fused is not None else r.get("rerank_score"),
        strategy=r.get("source_strategy"), rerank_score=r.get("rerank_score"),
        found_by=r.get("found_by"), context=block,
        split_passage_ids=list(r.get("split_passage_ids") or []),
        member_ids=list(r.get("member_ids") or []), build_id=build_id,
        **{f: r.get(f) for f in SOURCE_FIELDS},
    )


def _sources(req: QueryRequest, results: list[dict], *, r3_evidence: bool = False) -> list[Source]:
    if not req.include_sources:
        return []
    # the exact blocks the generator saw, so an evaluation judge sees the same text
    blocks = (build_context_blocks(results, r3_evidence=r3_evidence) if req.include_context
              else [None] * len(results))
    build_id = context.active().build.build_id
    return [_source(r, block, build_id) for r, block in zip(results, blocks)]


AnyCard = Card | gen_card.Card | KinCard


def _evidence(card: AnyCard | None) -> tuple[str, ...]:
    """The verse keys the card's rows rest on."""
    if card is None:
        return ()
    if isinstance(card, gen_card.Card):
        return gen_card.evidence(context.active().gen, card.rows)
    return tuple(card.evidence)


def _aux_card(card: AnyCard | None) -> AuxCard | None:
    if card is None:
        return None
    if isinstance(card, KinCard):
        return AuxCard(kind="kin", text=card.text, seeds=list(card.seeds), kings=list(card.persons),
                       lines=card.lines, evidence=list(card.evidence),
                       layer_sha256=context.active().kg.sha256, seed_source=card.read_by)
    if isinstance(card, gen_card.Card):
        gen = context.active().gen
        return AuxCard(kind="gen", text=card.g_block, seeds=[gen.name[x] for x in card.seeds],
                       kings=list(card.seeds), lines=len(card.lines),
                       evidence=list(_evidence(card)), layer_sha256=gen.gen_layer_sha256,
                       seed_source="rule")
    return AuxCard(text=card.text, seeds=[f"{KINGDOM_NAMES[kd]}｜{nm}" for kd, nm in card.seeds],
                   kings=list(card.kings), lines=card.lines, evidence=list(_evidence(card)),
                   layer_sha256=card.layer_sha256, seed_source=card.seed_source)


async def _answer(req: QueryRequest, results: list[dict], card: AnyCard | None, *, r3_evidence: bool = False) -> str:
    """The generated answer, block numbers cited as chapters put right (utils.citations)."""
    if req.retrieval_only:
        return ""
    if r3_evidence:
        # The verse-labelled prompt has no numbered blocks to mistake for chapters.
        if isinstance(card, KinCard) and card.read_by == kin_calc.CALCULATED:
            return await present_proof(req.question, results, card.text)
        return await generate_answer(req.question, results, _aux_block(card), r3_evidence=True)
    answer = await generate_answer(req.question, results, _aux_block(card))
    return fix_block_chapters(answer, results, req.question, _evidence(card))


def _aux_block(card: AnyCard | None) -> str | None:
    if isinstance(card, gen_card.Card):
        return card.g_block
    return card.text if card else None


def _on(asked: bool | None, default: bool, req: QueryRequest) -> bool:
    """``asked`` when given; else ``default``, but never in the dense-only or graph-off arms (a
    card is a graph-side operation, so those ablations stay card-free)."""
    if asked is not None:
        return asked
    use_graph = settings.rag_use_graph if req.use_graph is None else req.use_graph
    return default and use_graph and not req.semantic_only


def _card_on(req: QueryRequest) -> bool:
    return _on(req.use_regnal_card, settings.rag_regnal_card, req)


def _gen_card_on(req: QueryRequest) -> bool:
    return _on(req.use_gen_card, settings.rag_gen_card, req)


async def _card(req: QueryRequest, results: list[dict]) -> Card | None:
    """The chronology card when it is on and the question is one it was confirmed for."""
    if not _card_on(req) or req.retrieval_only or not results:
        return None
    return await chronology_card(req.question, build_context(results), context.active().regnal)


def _gen_card(req: QueryRequest, results: list[dict]) -> gen_card.Card | None:
    """The Genesis age card when it is on and its rule takes the question; never where the regnal
    trigger fires, whether or not a chronology card was built (D3: the GEN confirmation set's
    population is the questions it does not take)."""
    active = context.active()
    if active.gen is None or not _gen_card_on(req) or req.retrieval_only or not results:
        return None
    regnal = active.regnal
    if regnal is not None and regnal_trigger(req.question, regnal.names, regnal.blockers).fired:
        return None
    return gen_card.card_of(req.question, active.gen)


def _keyword_slot_on(req: QueryRequest) -> bool:
    """``use_keyword_slot`` when given; else RAG_KEYWORD_SLOT, but never for semantic_only (the
    dense-only baseline stays dense-only). Not a graph operation: use_graph does not touch it."""
    if req.use_keyword_slot is not None:
        return req.use_keyword_slot
    return settings.rag_keyword_slot and not req.semantic_only


async def _with_kin_read(req: QueryRequest, results: list[dict], stats: dict, card: AnyCard | None
                         ) -> tuple[AnyCard | None, dict]:
    """The kinship card of a question that describes its people, when no card was made and an answer is to
    be generated (utils.kg.kin_read): the card, and the stats with what the reading did in ``kin_card``
    (its Cypher and its time on top of what the rule's card, which found nothing, had spent)."""
    if card is not None or req.retrieval_only or not results:
        return card, stats
    active = context.active()
    if not graph_stage.reads_kin(req.question, stats, active):
        return card, stats
    read = await graph_stage.read_kin(req.question, results, active)
    rule = stats.get("kin_card") or {}
    said = replace(read, n_cypher=read.n_cypher + rule.get("n_cypher", 0), ms=round(read.ms + rule.get("ms", 0.0), 2))
    return (read if read.text else None), {**stats, "kin_card": said.to_stats()}


async def _with_keyword_slot(req: QueryRequest, results: list[dict], stats: dict
                             ) -> tuple[list[dict], dict]:
    """The results with the keyword slot's passage last, when it is on (utils.retrieval.keyword_slot)."""
    if not _keyword_slot_on(req):
        return results, stats
    slot = await keyword_slot.pick(req.question, results, context.active().keywords)
    return keyword_slot.apply(results, stats, slot)


@router.post(
    "/query",
    response_model=QueryResponse,
    summary="RAG 聖經查詢",
)
async def rag_query(req: QueryRequest):
    """
    主 RAG 查詢端點。

    流程: 經文引用偵測 → 路由檢索 →（無明寫引用的路由）走圖與親屬卡 → 去重 → 重排序 →
    上下文組裝 →（王朝年代題）年表卡,（其餘的創世記年歲題）年歲卡,（親屬題）親屬卡 →（開啟時）
    關鍵字留一格 →（有親屬詞但規則讀不出人的題）小模型讀題指認人物、圖上算關係的親屬卡 →
    回答生成 → 段號誤當章號的引用改正。
    """
    context.active()  # 503 before any work when no build is served
    if req.semantic_only:
        intent = {"type": "semantic_only", "verse_refs": [], "rejected_refs": []}
    else:
        intent = classify_intent(req.question)

    results, stats = await retrieve_and_rerank(
        query=req.question, verse_refs=intent["verse_refs"], top_k=req.top_k,
        use_graph=req.use_graph, semantic_only=req.semantic_only,
        fusion_alpha=req.fusion_alpha, graph_strategies=req.graph_strategies,
    )
    # the kinship card was made during retrieval, and never for a question the other two claim; with no prompt
    # to go to (retrieval_only) it stays in the stats, as the other two are not even built then
    card = await _card(req, results) or _gen_card(req, results) or (
        None if req.retrieval_only else kin_card.from_stats(stats))
    # after the cards: the chronology card's seeds read the results without the keyword slot, and so
    # does the graph trace (a walked passage the slot brought in is no passage the walk confirmed)
    retrieved = results
    results, stats = await _with_keyword_slot(req, results, stats)
    # Chronology and Genesis have their own validated reading and answer templates.
    enabled = settings.rag_r3_evidence if req.use_r3_evidence is None else req.use_r3_evidence
    use_evidence = (enabled and stats.get("route_used") == "R3" and not req.retrieval_only
                    and bool(results) and (card is None or isinstance(card, KinCard)))
    stats["r3_evidence_used"] = use_evidence
    if use_evidence:
        calculation = await kin_calc.calculate(req.question, results, stats, context.active())
        if calculation is not None:
            stats["kin_calculation"] = calculation.to_stats()
            if calculation.text:
                card = calculation
    # R2 may check the requested chapter after retrieval. Never enable a graph walk on R1/R2.
    chapter = None
    refs = intent["verse_refs"]
    paths = req.use_kin_paths or req.use_kin_extract or req.use_kin_bridge
    semantics = req.use_kin_semantics or paths
    if (semantics and req.use_graph is True and stats.get("route_used") == "R2"
            and len(refs) == 1 and not intent.get("rejected_refs")
            and refs[0].verse_start is None and refs[0].chapter_end is None):
        chapter = (refs[0].book_id, refs[0].chapter)
    grounded = False
    if ((req.use_local_kin or req.use_kin_witness or semantics or req.use_grounded_answer)
            and not req.retrieval_only and not req.semantic_only
            and (chapter or stats.get("route_used") in graph_stage.ROUTES) and results
            and (card is None or isinstance(card, KinCard))):
        prepared = await grounding.prepare(
            req.question, results, stats, card, context.active(),
            witness=req.use_kin_witness or semantics,
            semantics=semantics, paths=paths, extract=req.use_kin_extract,
            bridge=req.use_kin_bridge, chapter=chapter,
            allow_regnal=settings.rag_regnal_card if req.use_regnal_card is None else req.use_regnal_card,
            keyword=chapter is None and req.use_grounded_answer and _keyword_slot_on(req),
            use_graph=req.use_graph is not False and stats.get("use_graph", True),
        )
        grounded = ((req.use_grounded_answer and chapter is None)
                    or prepared.audit["method"] in ("local", "witness", "semantic", "paths", "extract", "direct", "bridge"))
        if grounded:
            results, card = prepared.sources, prepared.card
            stats["grounding"] = prepared.audit
    # An inconclusive calculation leaves the ordinary reading and card intact.
    card, stats = await _with_kin_read(req, results, stats, card)
    if grounded and stats["grounding"]["method"] == "generated":
        answer = await grounding.generate(req.question, results, _aux_block(card), stats["grounding"])
    else:
        answer = await _answer(req, results, card, r3_evidence=use_evidence or grounded)
    verify_roles = req.use_answer_roles or req.use_semantic_plan
    verify_parts = req.use_answer_parts or verify_roles
    if ((req.use_answer_verify or verify_parts) and not req.retrieval_only and answer and results
            and "生成回答時發生錯誤" not in answer
            and (card is None or isinstance(card, KinCard) and card.read_by != kin_calc.CALCULATED)):
        answer, stats["answer_verification"] = await answer_verify.check(
            req.question, answer, results, context.active().lexicon)
        if verify_parts and stats["answer_verification"]["status"] in (
                "unchanged", "citation", "abstain", "rejected", "unavailable"):
            answer, stats["answer_parts"] = answer_parts.check(
                req.question, answer, results, context.active().lexicon)
            if verify_roles and stats["answer_parts"]["status"] == "unresolved":
                answer, stats["answer_roles"] = answer_roles.check(
                    req.question, answer, results, context.active().lexicon)
                if req.use_semantic_plan and stats["answer_roles"]["status"] in ("unbound", "unresolved"):
                    answer, stats["semantic_plan"] = await semantic_plan.check(
                        req.question, answer, results, context.active().lexicon)
    if (req.use_bidirectional_kin and not req.retrieval_only and not req.semantic_only
            and results and answer and "生成回答時發生錯誤" not in answer
            and (card is None or isinstance(card, KinCard))):
        answer, stats["bidirectional_kin"] = bidirectional.check(
            req.question, answer, results, context.active().lexicon)
    if ((req.use_entity_resolution or req.use_subquestion_check)
            and not req.retrieval_only and not req.semantic_only
            and results and answer and "生成回答時發生錯誤" not in answer
            and (card is None or isinstance(card, KinCard) and card.read_by != kin_calc.CALCULATED)):
        answer, stats["evidence_review"] = await evidence_review.check(
            req.question, answer, results, context.active().lexicon,
            entities=req.use_entity_resolution, subquestions=req.use_subquestion_check,
            selective=req.use_selective_review)
    return QueryResponse(
        answer=answer,
        sources=_sources(req, results, r3_evidence=use_evidence or grounded),
        intent=IntentInfo(type=intent["type"],
                          verse_refs=[ref.display for ref in intent["verse_refs"]],
                          rejected_refs=intent.get("rejected_refs", [])),
        retrieval_stats=RetrievalStats(**stats),
        aux_card=_aux_card(card),
        graph_trace=graph_trace.of(stats, retrieved, card, generated=not req.retrieval_only),
    )
