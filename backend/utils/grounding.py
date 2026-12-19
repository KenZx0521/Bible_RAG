"""Opt-in evidence handling for generated answers. Keep quoted evidence tied to verse units."""
from __future__ import annotations

from dataclasses import dataclass
import logging
import re

from config import settings
from database import postgres
from utils.generator import build_context, build_messages
from utils.kg import kin_bridge, kin_calc, kin_card, kin_extract, kin_local, kin_paths, kin_read, kin_semantic, kin_witness
from utils.llm import get_llm_client
from utils.retrieval import candidates, keyword_slot

logger = logging.getLogger(__name__)
LABEL = "clause_keyword"
_CLAUSE = re.compile(r"[，,；。？！?]|(?:後來)?(?:另一位|另一個|和那位|與那位)")
_TAG = re.compile(r"【([^【】\n]{1,160})】")
_MARK = re.compile(r"[\s，、。；：：「」『』！？,.:；“”‘’*（）()]+")
_INSTRUCTIONS = """
先把問題裡不同的人、地方或情節分開查證。若問是否同一位，明確回答，分別寫出各自的身分證據。
區分人物說的話、吩咐和實際行動。若問題提到的稱號或事蹟與同名記載不同，排除不符者。
對每個子問給簡短具體的結論，別漏掉另一人、反向稱謂、代數、地點或時間。可以依明載的關係推出結論。
以原文中的長子與幼子、兄姊與弟妹等明示長幼為準。不要只抄資料而漏答關係。
每個要點後列出直接支持它的一或多個經節。每個經節各用一個【書卷 章:節｜原文片段】。
分隔符號｜後照抄該節最有關的連續 6 至 24 個字，不用省略號，不要改字或拼接。只引用看到的經文。
不要引用整段章節或自行編造出處。回答不得引入未核實的背景細節。缺證的子問請具體指出，仍需回答其餘子問。
"""


def _parts(question: str) -> list[str]:
    clauses = [s.strip() for s in _CLAUSE.split(question) if len(s.strip()) >= 6]
    # Do not multiply keyword reads for short, single-focus questions.
    if len(clauses) < 2:
        return []
    return list(dict.fromkeys(clauses))[:5]


async def _expand(question: str, sources: list[dict], index: keyword_slot.Index | None) -> list[dict]:
    """One batched lookup. Keep up to three disjoint passages covering missing clause wording."""
    parts = _parts(question)
    if index is None or not parts:
        return []
    ranked = [(p, index.top(p, 6)) for p in parts]
    hits = {h.record_id: h for _, group in ranked for h in group}
    if not hits:
        return []
    rows = await postgres.fetch_sources([i for i, h in hits.items() if h.kind == "passage"],
                                        [i for i, h in hits.items() if h.kind == "chunk"])
    seen = [set(keyword_slot.terms(s.get("content") or "")) for s in sources]
    extra = []
    remaining = 2800
    for part, group in ranked:
        terms = set(keyword_slot.terms(part))
        prior = max((len(t & terms) for t in seen), default=0)
        for h in group:
            src = rows.get(h.record_id)
            if not src or not src.get("content") or len(src["content"]) > remaining:
                continue
            if any(src["id"] == old["id"] or candidates.shares_verse(src, old) for old in [*sources,*extra]):
                continue
            covered = set(keyword_slot.terms(src["content"]))
            match = terms & covered
            # Require either a better matching passage or a new combination
            # with a term missing from all passages already in context.
            if len(match) < 3 or (len(match) <= prior and not match.difference(*seen)):
                continue
            extra.append(dict(src, source_strategy=LABEL, found_by=[LABEL], weight=0.0))
            seen.append(covered)
            remaining -= len(src["content"])
            break
        if len(extra) == 3:
            break
    return extra


@dataclass(frozen=True)
class Prepared:
    sources: list[dict]
    card: kin_card.KinCard | None
    audit: dict


async def prepare(question, sources, stats, card, active, *, keyword: bool, use_graph: bool,
                  witness: bool = False, semantics: bool = False, paths: bool = False,
                  extract: bool = False, bridge: bool = False, allow_regnal: bool = False,
                  chapter: tuple[str, int] | None = None) -> Prepared:
    """Retain successful proofs. Only additional evidence for generation uses the keyword index."""
    audit = {"method": "generated", "added": []}
    if card is not None and card.read_by == kin_calc.CALCULATED:
        audit["method"] = "graph_or_list"
    elif use_graph and "kin_card" in stats.get("graph_strategies", ()):
        local = kin_local.prove(question, sources, active.lexicon) if chapter is None else None
        if local:
            card = local
            stats["kin_calculation"] = local.to_stats()
            audit["method"] = "local"
        elif witness:
            verified = None
            if chapter is None:
                verified = await kin_witness.prove(question, sources, active, allow_regnal=allow_regnal)
            method = "witness"
            if not verified and semantics:
                method = "semantic"
                verified = await kin_semantic.select(question, sources, active,
                                                     allow_regnal=allow_regnal and chapter is None, chapter=chapter)
            if not verified and paths:
                result = await kin_paths.prove(question, sources, active.lexicon, chapter=chapter)
                method = "paths"
                if not result and (bridge or extract):
                    reader = kin_bridge if bridge else kin_extract
                    trace = stats["kin_extraction"] = {}
                    result = await reader.prove(question, sources, active.lexicon, chapter=chapter, audit=trace)
                    method = trace.get("method", "extract")
                if result:
                    verified = result.kind, result.card
                    audit["edges"] = result.edges
                    if method in ("extract", "direct", "bridge"):
                        audit["inferred_links"] = sum(not e["extracted"] for e in result.edges)
            if verified:
                kind, card = verified
                stats["kin_calculation"] = card.to_stats()
                audit.update(method=method, proof=kind)
    if audit["method"] == "generated" and keyword:
        try:
            extra = await _expand(question, sources, active.keywords)
        except Exception as exc:
            logger.warning("Clause retrieval skipped: %r", exc)
            stats["strategy_errors"] = {**stats.get("strategy_errors", {}), LABEL: str(exc)[:200]}
        else:
            if extra:
                sources = [*sources, *extra]
                audit["added"] = [s["id"] for s in extra]
                stats["strategies_used"] = [*stats.get("strategies_used", []), LABEL]
    return Prepared(sources, card, audit)


def _plain(text: str) -> str:
    return _MARK.sub("", text)


def _bind(answer: str, sources: list[dict], stats: dict) -> str:
    """Verify literal excerpts, not the model's interpretation of them.

    When a fragment is repeated, the original label must disambiguate it.
    No guess based on the nearest verse, numbering, or approximate text.
    """
    corpus = {}
    for source in sources:
        for v in kin_read.verses_of(source):
            corpus.setdefault(kin_card.verse_ref(v.unit), set()).add(_plain(v.text))
    checked = dict(matched=0, relocated=0, rejected=0, label_only=0)

    def attach(match):
        tag = match[1].strip()
        pieces = re.split("[｜|]", tag, maxsplit=1)
        label = pieces[0].strip()
        quoted = _plain(pieces[1]) if len(pieces) == 2 else ""
        if quoted:
            witnesses = [k for k, texts in corpus.items() if any(quoted in t for t in texts)]
            if len(quoted) >= 2 and label in witnesses:
                checked["matched"] += 1
                return f"【{label}】"
            if len(quoted) >= 5 and len(witnesses) == 1:
                checked["relocated"] += 1
                return f"【{witnesses[0]}】"
        if label in corpus and len(pieces) == 1:
            checked["label_only"] += 1
            return f"【{label}】"
        checked["rejected"] += 1
        return "〔引文未核實〕"

    text = _TAG.sub(attach, answer)
    stats["citations"] = checked
    if not (checked["matched"] or checked["relocated"] or checked["label_only"]):
        return text + "\n\n未能核實回答所用的經節，請對照原文。"
    return text


async def generate(question: str, sources: list[dict], block: str | None, stats: dict) -> str:
    """Use the existing model and one answer call. Preserve every substantive claim during checking."""
    messages = build_messages(question, build_context(sources, r3_evidence=True), block, r3_evidence=True)
    messages[0]["content"] += _INSTRUCTIONS
    try:
        raw = await get_llm_client().chat(messages=messages, temperature=settings.llm_temperature,
                                          max_tokens=settings.llm_max_tokens)
    except Exception:
        logger.exception("Grounded answer generation failed")
        return "生成回答時發生錯誤。"
    if not raw:
        return "生成回答時發生錯誤。"
    return _bind(raw, sources, stats)
