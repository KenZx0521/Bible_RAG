"""The graph side of retrieval adds walk, kinship and R3 co-mention evidence to the pool.

Runs after a route gathered its pool and before ranking, on the routes that have no written reference
to look up (R3-R6 and fallback), with the graph on and the strategy allowed, on a build with a graph.
Everywhere else it sends no Cypher. Nothing here can fail a request: Neo4j not answering, and any bug
below, becomes a ``skip_reason`` in the stats and the question goes on without the graph.

After ranking, and only when an answer is to be generated, ``read_kin`` may add the kinship card the rule
could not make: the question has a kinship word but names no one the rule can read, so the generator's
model is asked whom it is about (``kin_read``, the strategy of that name) and the graph says how they are
related. It reads the passages the answer will be generated from, so it comes after the keyword slot.
Where the rule read two written names and 關係 and found no one or no path, the model could only name the
same two: it is not asked (on 500 general questions that was eight of the ten the rule found nothing for).

The kinship card leaves a question to the chronology and Genesis cards when their own rule claims it,
whether or not they then give a card: the regnal trigger fired (its card can still abstain), or the
Genesis rule found its chain pair (a fired trigger, or one abstaining after that, from step 6 on; its
steps 2-5 say the question is not its own). This checks their triggers and not their cards: those
run later, and only when generating.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from typing import Any, Mapping

from config import settings
from database import neo4j_db
from serving import context
from serving import graph as serving_graph
from utils import gencard
from utils.kg import kin_card, kin_people, kin_read
from utils.kg.kin_card import KinCard
from utils.regnal.trigger import trigger as regnal_trigger
from utils.retrieval import graph_walk, person_pair
from utils.retrieval.graph_walk import Walk

logger = logging.getLogger(__name__)

ROUTES = frozenset({"R3", "R4", "R5", "R6", "fallback"})
WALK, KIN, KIN_READ = "graph_walk", "kin_card", "kin_read"
PAIR = person_pair.LABEL
KIN_EVIDENCE = "kin_evidence"
ERROR = "error"
# the rule's card when the reading step may still try: none, or one that found no person or no edge
_FOUND_NOTHING = frozenset({None, kin_card.NO_PERSON, kin_card.NO_EDGE})
_GEN_CHAIN_STEP = 6     # gencard's step 6 on read a question with exactly one chain pair


@dataclass(frozen=True)
class GraphSide:
    walk: Walk | None = None
    kin: KinCard | None = None
    pair: person_pair.Pairs | None = None


def other_card_claims(question: str, active: context.Active) -> bool:
    """Whether the chronology or the Genesis card's rule claims the question."""
    regnal = active.regnal
    if regnal is not None and regnal_trigger(question, regnal.names, regnal.blockers).fired:
        return True
    if active.gen is None:
        return False
    hit = gencard.trigger(question, active.gen)
    return hit.fired or hit.step >= _GEN_CHAIN_STEP


async def _walk(query: str, pool: list[dict], strategies: list[str], errors: dict[str, str],
                active: context.Active) -> Walk:
    try:
        walk = await graph_walk.walk(graph_walk.seed_passages(pool), graph_walk.seed_names(query, active.lexicon),
                                     active.build.build_id)
    except Exception as exc:  # noqa: BLE001 — the question goes on without the graph
        logger.warning("graph_walk failed: %r", exc)
        return Walk(skip_reason=ERROR)
    weights = graph_walk.walk_weights(walk.passages)
    if weights:
        await graph_walk.absorb(pool, weights, graph_walk.LABEL, errors)
        strategies.append(graph_walk.LABEL)
    return walk


async def _kin(query: str, pool: list[dict], strategies: list[str], errors: dict[str, str],
               active: context.Active, conclude: bool) -> KinCard:
    try:
        card = await kin_card.build(query, pool, active.lexicon, active.build.build_id, conclude)
    except Exception as exc:  # noqa: BLE001 — the question goes on without the card
        logger.warning("kin_card failed: %r", exc)
        return kin_card.skipped(ERROR)
    if card.passages:
        await graph_walk.absorb(pool, {pid: settings.kin_evidence_weight for pid in card.passages},
                                KIN_EVIDENCE, errors)
        strategies.append(KIN_EVIDENCE)
    return card


async def _ready_or_skip() -> str | None:
    """None when the graph can be read, else why not."""
    status = await serving_graph.usable()
    return None if status.ready else status.state


async def run(query: str, pool: list[dict], strategies: list[str], errors: dict[str, str],
              allowed: frozenset[str], active: context.Active, pair_names: tuple[str, ...] = ()) -> GraphSide:
    """What the graph adds to ``pool`` (in place) and the card it found for the prompt. Never raises."""
    seeds = pair_names[:person_pair.MAX_NAMES] if PAIR in allowed and len(pair_names) >= 2 else ()
    try:
        return await _run(query, pool, strategies, errors, allowed, active, seeds)
    except Exception as exc:  # noqa: BLE001 — the question goes on without the graph
        logger.warning("graph side failed: %r", exc)
        return GraphSide(Walk(skip_reason=ERROR) if WALK in allowed else None,
                         kin_card.skipped(ERROR) if KIN in allowed else None,
                         person_pair.Pairs(seeds, skip_reason=ERROR) if seeds else None)


async def _run(query: str, pool: list[dict], strategies: list[str], errors: dict[str, str],
               allowed: frozenset[str], active: context.Active, seeds: tuple[str, ...]) -> GraphSide:
    walks = WALK in allowed
    asks = (KIN in allowed and kin_card.wants(query, active.lexicon)
            and not other_card_claims(query, active))
    if not walks and not asks and not seeds:
        return GraphSide()
    not_ready = await _ready_or_skip()
    if not_ready:
        return GraphSide(Walk(skip_reason=not_ready) if walks else None,
                         kin_card.skipped(not_ready) if asks else None,
                         person_pair.Pairs(seeds, skip_reason=not_ready) if seeds else None)
    walk = await _walk(query, pool, strategies, errors, active) if walks else None
    timed_out = walk is not None and walk.skip_reason == neo4j_db.TIMEOUT
    kin = None
    if asks:
        kin = (kin_card.skipped(neo4j_db.TIMEOUT) if timed_out else
               await _kin(query, pool, strategies, errors, active, KIN_READ in allowed))
        timed_out = timed_out or kin.skip_reason == neo4j_db.TIMEOUT
    if not seeds:
        return GraphSide(walk, kin)
    if timed_out:
        return GraphSide(walk, kin, person_pair.Pairs(seeds, skip_reason=neo4j_db.TIMEOUT))
    pair = await person_pair.search(seeds, pool, active.build.build_id)
    if pair.matches:
        weights = {row["passage"]: person_pair.WEIGHT for row in pair.matches}
        await graph_walk.absorb(pool, weights, PAIR, errors)
        strategies.append(PAIR)
    return GraphSide(walk, kin, pair)


def _already_asked(query: str, rule: Mapping[str, Any], active: context.Active) -> bool:
    """Whether the rule's card already asked the graph all the reading step could: it read 關係 and the
    names written with it, and found no person or no path for them."""
    if rule.get("skip_reason") is None:
        return False
    cue = kin_people.read_question(query, active.lexicon).reading.cue
    return cue is not None and cue.only_relation


# the walk's skip reasons that say Neo4j did not answer it
_NO_ANSWER = frozenset({neo4j_db.TIMEOUT, neo4j_db.UNAVAILABLE, neo4j_db.SKIPPING, neo4j_db.AUTH, neo4j_db.ERROR,
                        neo4j_db.NOT_CONFIGURED})


def _reads_kin(query: str, stats: Mapping[str, Any], active: context.Active) -> bool:
    rule = stats.get("kin_card") or {}
    walk = stats.get("graph_walk") or {}
    pair = stats.get("person_pair") or {}
    return (active.kg is not None and KIN_READ in (stats.get("graph_strategies") or ())
            and (stats.get("kin_calculation") or {}).get("skip_reason") not in _NO_ANSWER
            and stats.get("route_used") in ROUTES and walk.get("skip_reason") not in _NO_ANSWER
            and pair.get("skip_reason") not in _NO_ANSWER
            and rule.get("skip_reason") in _FOUND_NOTHING and not rule.get("text")
            and kin_read.wants(query, active.lexicon) and not _already_asked(query, rule, active)
            and not other_card_claims(query, active))


def reads_kin(query: str, stats: Mapping[str, Any], active: context.Active) -> bool:
    """Whether the reading step is for this question: the build has a graph, the strategy is on, the route
    has no written reference, the question has a kinship word, no other card's rule claims it, and the
    rule's own card found nothing it has not already asked the graph (a graph that timed out or did not
    answer is not asked again). No model, no Neo4j. Never raises."""
    try:
        return _reads_kin(query, stats, active)
    except Exception as exc:  # noqa: BLE001 — the question goes on without the card
        logger.warning("kin_read check failed: %r", exc)
        return False


async def read_kin(query: str, results: list[dict], active: context.Active) -> KinCard:
    """The card of the people the model reads the question to be about, or why there is none. Never raises."""
    try:
        not_ready = await _ready_or_skip()
        if not_ready:
            return replace(kin_card.skipped(not_ready), read_by=kin_card.MODEL)
        reading = await kin_read.read(query, results, active.lexicon)
        said = {"read_by": kin_card.MODEL, "read_ms": reading.ms, "read_dropped": reading.dropped,
                "read": tuple((p.surface, p.unit) for p in reading.people)}
        if not reading.found:
            return KinCard(skip_reason=reading.skip_reason, **said)
        card = await kin_card.build_read(query, reading.people, reading.cue, reading.maternal, results,
                                         active.lexicon, active.build.build_id)
        return replace(card, **said)
    except Exception as exc:  # noqa: BLE001 — the question goes on without the card
        logger.warning("kin_read side failed: %r", exc)
        return replace(kin_card.skipped(ERROR), read_by=kin_card.MODEL)
