"""
Pydantic v2 response models.
"""

from pydantic import BaseModel


class Source(BaseModel):
    # The record's id in the build's grammar; every one parses with
    # ragcommon.ids.parse: a passage (ps:), a chunk (ck:), for a verse lookup
    # the verse record (vs:{unit}) when it is one unit, else its slot range
    # (vr:{start_key}~{end_key}), or for an R2/R5 chapter block the chapter key
    # (rom.8). Read `kind` and start_key/end_key for the span.
    id: str
    book: str
    chapter: int | None = None
    title: str
    # chapter-internal integer range ("19-31", "2-3")
    verse_range: str = ""
    score: float | None = None
    # Retrieval provenance for eval diagnostics: which strategy surfaced this
    # candidate (hybrid_hybrid / verse_direct / event_registry / ...) and the raw
    # reranker score when `score` is the fused score.
    strategy: str | None = None
    rerank_score: float | None = None
    # Every strategy that returned this passage, first-seen order.
    found_by: list[str] | None = None
    # Exact context block fed to the generator for this source
    # (`[i] 書卷 第N章 - 標題 (節)` + text). Only when include_context=true.
    context: str | None = None
    # passage | chunk | verse | chapter (a chapter block: the chapter's passages,
    # each under its 【title】, as one source; see member_ids)
    kind: str | None = None
    # first and last verse key covered ("act.9.19b" marks a second half)
    start_key: str | None = None
    end_key: str | None = None
    # the passage holding the record (for a verse lookup: of its first unit)
    passage_id: str | None = None
    # every passage the record spans, when more than one (a verse a mid-verse
    # heading cuts, or a verse range crossing passages)
    split_passage_ids: list[str] = []
    # a chapter block's passages in canonical order (empty for every other kind);
    # count a block through them wherever a source must be one passage (MRR, gold slots)
    member_ids: list[str] = []
    build_id: str | None = None


class IntentInfo(BaseModel):
    type: str
    entities: list[str] = []
    verse_refs: list[str] = []
    # reference-shaped text that names no verse of this edition (e.g. 約翰福音3:99)
    rejected_refs: list[str] = []


class RetrievalStats(BaseModel):
    strategies_used: list[str] = []
    total_candidates: int = 0
    reranked_top_k: int = 0
    route_used: str = ""
    r3_evidence_used: bool = False
    kin_extraction: dict | None = None  # structured reader status, including abstentions
    evidence_review: dict | None = None
    bidirectional_kin: dict | None = None
    semantic_plan: dict | None = None
    answer_roles: dict | None = None
    answer_parts: dict | None = None
    answer_verification: dict | None = None
    grounding: dict | None = None  # proof method, appended source ids, literal citation checks
    strategy_errors: dict[str, str] = {}
    use_graph: bool = True
    # Graph strategies allowed for this request (they only run when use_graph).
    graph_strategies: list[str] = []
    # Effective rank-fusion alpha for this request (None = fusion disabled).
    fusion_alpha: float | None = None
    # Event-registry events (ev ids; the contract's events[].legacy_ids and
    # retired[].merged_into map R1 ids to them) the question triggered; their anchors
    # appear as extra sources (strategy "event_registry") after the top-k.
    event_registry_events: list[str] = []
    # What the graph walk did (utils.retrieval.graph_walk.Walk.to_stats); None when it did not run.
    graph_walk: dict | None = None
    # R3 passages mentioning two or more distinct names from the question.
    person_pair: dict | None = None
    # What the kinship card did (utils.kg.kin_card.KinCard.to_stats); None when it did not run.
    kin_card: dict | None = None
    kin_calculation: dict | None = None  # directed R3 kinship proof or why it was withheld
    # What the keyword slot did (utils.retrieval.keyword_slot.Slot.to_stats): {id, rank, score,
    # looked_at}, id None when it appended nothing; None when it was off. Its passage is the last
    # source (strategy "keyword").
    keyword_slot: dict | None = None


class AuxCard(BaseModel):
    """The card the generator answered with: kind "regnal", the chronology card (utils.regnal),
    "gen", the Genesis age card (utils.gen_card), or "kin", the kinship card (utils.kg.kin_card).
    text is the block exactly as the prompt held it, evidence the verse keys its rows rest on."""
    kind: str = "regnal"
    text: str
    seeds: list[str] = []          # 「國別｜王名」 (the seed call's, or the rule-seeded nodes'); gen: the two names; kin: the people asked about
    kings: list[str] = []          # chain node ids: the regnal layer's, the Genesis layer's (G05.xx, G11.xx); kin: Person ids
    lines: int = 0                 # derivation lines
    evidence: list[str] = []
    layer_sha256: str              # regnal_layer.json's sha256, gen_layer.json's, or kg_meta.json's
    seed_source: str | None = None  # "rule" (seeds read from the question) or "gemma" (the seed call)


class GraphOp(BaseModel):
    """One graph-side operation a request ran (utils.graph_trace). hops: the longest stretch of
    explicit edges its derivation covered; two or more is a graph walk, less is a lookup."""
    op: str                        # event_registry | graph_walk | person_pair | kin_card | kin_calculation | regnal_card | gen_card
    hops: int = 0                  # graph_walk: how far the passages it brought in were, else its longest path
    nodes: list[str] = []          # what it visited: event ids, chain node ids in chain order; graph_walk: Name ids
                                   # then passage ids; kin_card: Person ids
    edges: list[list[str]] = []    # [from, type, to]; kin_card: [from, type, to, verse key]
    injected: str = "none"         # where its result went: context | prompt | answer | none
    passages: list[str] = []       # the passages it put in the context: graph_walk, those it brought into the top-k
    confirmed: list[str] = []      # graph_walk: what it reached too and dense had found: no change to the context
    seeds: list[str] = []          # graph_walk: its seed passages, then the question's Name ids
    names: list[str] = []          # graph_walk: the Names it crossed; kin_card: the labels of nodes
    walked: list[str] = []         # graph_walk: every passage it scored, best first
    n_cypher: int = 0              # Cypher queries it sent
    ms: float | None = None        # how long those took; None for what reads no graph
    skip_reason: str | None = None  # why it found nothing to give: Neo4j not answering, no person, no edge


class QueryResponse(BaseModel):
    answer: str
    sources: list[Source] = []
    intent: IntentInfo
    retrieval_stats: RetrievalStats
    aux_card: AuxCard | None = None
    # Every graph-side operation that ran for this request; empty when none did.
    graph_trace: list[GraphOp] = []


class MidHeading(BaseModel):
    heading_id: str
    offset: int
    text: str


class VerseResponse(BaseModel):
    book_id: str
    book_name: str
    chapter: int
    verse: int | None = None
    # the whole unit: a merged unit's text once; an omitted slot's 「本譯本此節從缺」
    text: str = ""
    # the passage holding the unit (an old pericope is a new passage)
    pericope_id: str | None = None
    pericope_title: str | None = None
    verse_range: str = ""                 # the unit's label: "3", or "2-3" when merged
    unit_key: str | None = None
    status: str = "present"               # present | merged | omitted_variant
    footnote: str | None = None           # an omitted slot's variant footnote
    passage_id: str | None = None
    split_passage_ids: list[str] = []
    headings: list[MidHeading] = []       # headings printed inside the unit
    alias: str | None = None              # external verse number resolved (jhn.7.53->jhn.8.1)
    build_id: str | None = None


class ChapterResponse(BaseModel):
    id: str
    chapter_num: int
    book_name: str
    book_name_en: str
    total_verses: int
    # the chapter's passages in canonical order
    pericopes: list[dict]
    # superscription and book division texts (never returned by /verse)
    chapter_texts: list[dict] = []
    build_id: str | None = None


class HealthResponse(BaseModel):
    status: str
    services: dict[str, bool]
    # The pinned tokenizer fingerprints of the embedder and the reranker.
    encoder: dict[str, dict | None] = {}
    build_id: str | None = None
    # {build_id, ok, strict, mismatches}: any mismatch makes /health answer 503
    handshake: dict = {}
    # {state, reason, build_id, kg_sha256, nodes, edges, complete, neo4j_version} (serving.graph):
    # never changes the status
    graph: dict = {}
