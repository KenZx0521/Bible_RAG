"""R3 candidates linked to multiple names in the question.

Co-mention is a retrieval signal only. The kinship card owns any claim about
how the people are related. Already retrieved passages keep their provenance
and weight, including those represented by a single chunk.
"""

import logging
import time
from dataclasses import asdict, dataclass

from database import neo4j_db

logger = logging.getLogger(__name__)

LABEL = "person_pair"
MAX_NAMES = 6
MAX_PASSAGES = 5
WEIGHT = 0.65  # compete with ordinary dense candidates without reserving a slot


@dataclass(frozen=True)
class Pairs:
    seeds: tuple[str, ...]
    matches: tuple[dict, ...] = ()
    n_cypher: int = 0
    ms: float = 0
    skip_reason: str | None = None

    def to_stats(self) -> dict:
        return asdict(self)


def diversify(ranked: list[dict]) -> list[dict]:
    """Keep the best new passage in rank order. Use the rest only to fill an otherwise short list."""
    kept, extra = [], []
    seen = False
    for candidate in ranked:
        paired = candidate.get("source_strategy") == LABEL
        if paired and seen:
            extra.append(candidate)
        else:
            kept.append(candidate)
        seen = seen or paired
    return kept + extra


async def search(seeds: tuple[str, ...], pool: list[dict], build_id: str) -> Pairs:
    started = time.perf_counter()
    reads = neo4j_db.Reads(build_id)
    held = sorted({c.get("passage_id") or c["id"] for c in pool})
    matches, reason = (), None
    try:
        rows = await reads(LABEL, names=list(seeds), held=held, limit=MAX_PASSAGES)
        matches = tuple(rows)
    except neo4j_db.Skipped as exc:
        reason = exc.reason
    except Exception as exc:  # noqa: BLE001 — keep the walk and card when this read fails
        logger.warning("person_pair failed: %r", exc)
        reason = neo4j_db.ERROR
    return Pairs(seeds, matches, reads.n, round((time.perf_counter() - started) * 1000, 2), reason)
