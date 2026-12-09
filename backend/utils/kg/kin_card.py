"""The kinship card: what the graph says of how the people a question names are related.

The ends and who they mean: ``utils.kg.kin_people``. Two or more people: the shortest paths between each pair,
and then, from whoever the question asks about, a walk in the direction its cue says (``kin_cues``):
亞伯拉罕的兒子以撒的妻子 is the path from 亞伯拉罕 to 以撒, and 以撒's wife. A question that asked only for the 關係 of two
people has nothing more to say without a path. 同名, or people of one name with different parents that the pool
cannot tell apart: everyone of that name and their parents; such a card brings no passages to the context, since
it does not know whose they would be.

Every row is one edge of the graph with one verse, read as a sentence, and it says no more than the edge
does. The role of a parent edge is M when all its evidence writes a mother and P otherwise, and P is no
father: 拉結 -> 約瑟, 拔示巴 -> 所羅門 and 馬利亞 -> 雅各 are P (one verse writes 的兒子), so P reads 父母之一.
A Person is what the graph could tell apart, not one human being: 大衛 is two of them, one per testament
group, and a name's other people may be the same man, so a card says 筆 and 可能, never 不只一人. A card is not
a full list: only what the rules read (利亞 has rows for two of her sons), and it says so. Nor does SIBLING_OF
tell a brother from a sister: a question asking for one is told. No edge, no card: the prompt is then what it
is without a graph.

The trace (``edges``, ``nodes``, ``evidence``) is what the card shows: the edges of its path lines and of its rows.

With ``conclude`` (the kin_read strategy), a path between two people ends in a conclusion line: what the
path makes them to each other, as far as the graph can tell (``kin_terms``). On the complex-relation
questions the generator read the rows of a path and still did not name the relation. A conclusion is the
card asserting something, so it is said only when the pair is the pair that is asked and no other is in
sight. The rule's card concludes for a question that asks how the two people it names are related and
nothing else (``_asks_of_two``): with a third name, a kinship word to walk by (X 的祖父和 Y 是什麼關係), its
last 關係 asked of someone described, a word before the names that says which of a name is meant (先知
拿單和大衛), a book or a name written again anywhere (以斯帖記裡，亞哈隨魯和大流士…), or anything else said
in another clause or after the 關係 (身為先知，拿單和大衛是什麼關係; …是什麼關係？我是說那位先知), the pair its path
joins is not the pair that is asked. A pair the shortest path chose over
another connected pair of the same two names (``Pair.contested``) is shown without one. A path through two
records of one name (他拉 of Genesis, 拿鶴, 他拉 of Luke 3) concludes nothing: the two may be one man, and
the line called 亞伯拉罕 his own cousin; nor do two who share both a parent and a child (亞撒利雅 and 烏西雅
are one king), nor a pair one of whose paths is lineal but for a marriage (利百加 and 約瑟: the graph lacks
her own child, and the other path alone would make her his great-aunt). The conclusion lines come on top
of the rows the card has room for, so a card with them shows the same rows as the card without.

``build_read`` makes the card of the people the reading step named (``kin_read``): two people, the path
between them; one person and a kinship word, the walk that word asks for from that person. A name goes to
the people its verse mentions and their records listed apart (``_pinned``), and of those to the pair with
the shortest path. A verse none of the name's people mention bears no one out (``UNHELD``): a person only
described is then no one the graph knows, unless the name has one record and is asked of with another. That
record's path is listed with a note that only the name bears it out, and nothing is concluded: 亞哈隨魯 of
Esther is not the one record the graph has, the father of 大流士 the Mede. The mention units of a record are
not all its verses (摩西 has none in the New Testament), so a verse that writes someone the graph has next to
the one record bears it out all the same (``_borne_by_kin``: 亞倫 beside 摩西 at Acts 7:40), when the name
written can be no one else's: it has one record, or the record next to this one holds the verse itself
(亞散尼的兒子耶書亞 beside 甲篾 is not the 耶書亞 the graph has as his son, nor is 猶大 beside 以色列 the
nation the son of 雅各). A name the
question itself writes is kept without a verse, as the rules read one; with a verse read for it that no
record holds, it is noted and not concluded like a described one, and alone with a kinship word it gets no
card. A name read with no verse is the name and nothing more, whatever the question says of it (先知拿單
beside someone described: the shortest path took the 拿單 who is a son of 大衛): the path is listed and
nothing is concluded, so a conclusion is of two people a verse bears out each. One person alone has no
path to choose by: of several people with different parents only the verse tells which, and without it
there is no card (the pool held three verses of the patriarch for 希律 killed 雅各). What the question
writes before a name speaks as it does for the rules (亞利馬太的約瑟 is none of the 約瑟 the graph knows),
except that a description (在那裏作祭司的約拿單) is left to a verse that holds one of the name. 外祖父 with
no mother's edge gets no card either: such a card would show the father's parents.

Neo4j not answering is a ``skip_reason``, the same as finding nothing.
"""

from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass, field, replace
from itertools import combinations
from typing import Any, Iterable, Mapping, NamedTuple, Sequence

from config import settings
from database import neo4j_db
from ragcommon import books, ids
from ragcommon.routing import RoutingLexicon
from utils.kg import kin_cues, kin_people, kin_read, kin_terms
from utils.kg.kin_cues import CHILD_FIRST, SPOUSE_FIRST, Cue
from utils.kg.kin_people import End, Named, Person, Question

HEADER = "以下親屬關係依經文整理，只列已整理到的，可能不完整；若與經文段落不符，以經文為準。"
SIBLING_NOTE = "（親屬資料不分兄弟或姊妹，性別請依經文判斷。）"
NO_CUE, NO_PERSON, NO_EDGE = "no_cue", "no_person", "no_edge"
PARENT, SPOUSE, SIBLING = "PARENT_OF", "SPOUSE_OF", "SIBLING_OF"
ROLE_MOTHER = "M"
MAX_PAIRS = 3
MAX_WALKERS = 3
MAX_CONCLUSIONS = 2
_NAME_PARTS = "‧"                     # 西門‧彼得 holds 西門
UNHELD = "read_verse_unheld"           # none of the name's people mention the verse the reading step gave
# two who share a parent and a child: one person under two names, as far as the card can say
_ONE_UNDER_TWO_NAMES = frozenset({(kin_terms.UP, kin_terms.DOWN), (kin_terms.DOWN, kin_terms.UP)})
_CLAUSE_BREAKS = re.compile(r"[，。；！？,;!?\s]+")       # what parts a question into clauses, and blanks
# 甲和乙(兩人之間)(在血緣上)(是什麼)(親屬)關係: nothing but the asking between the two names and 關係, and no
# name joined before them (甲、乙和乙 of two people called 乙)
_TWO_AND_RELATION = re.compile(
    rf"(?<![和與及、跟同{kin_cues.MASK}]){kin_cues.MASK}+[和與及、跟同]{kin_cues.MASK}+(?:兩人|二人|兩個人|兩位|彼此)?(?:之間)?"
    rf"(?:在(?:血緣|親屬|家譜|家族|輩分)上)?(?:的|是|有|算是|到底是|究竟是)?(?:什麼|甚麼|怎樣的|怎麼樣的|何種|哪種|哪一種)?"
    rf"(?:樣的)?(?:親屬|親戚|血緣|家族)?{kin_cues.RELATION}")
# what may stand before the two names: 先知甲和乙是什麼關係 says which 甲, and the path does not know
_ASKING_LEAD = re.compile(
    r"(?:問[:：])?(?:所以|那麼|那)?(?:想?請問|請教|請告訴我|請說明|請解釋|試?說明|解釋|我?想知道|你知道)?(?:一下)?(?:到底|究竟)?"
    r"(?:(?:根據|按照|依照|在)?聖經(?:的?記載)?(?:中|裡|裏|上|裡面|當中)?的?)?")
# what may follow the 關係 that is asked: the asking itself (的關係是什麼, 是什麼關係呢), nothing that says more
_ASKING_TAIL = re.compile(r"(?:是|為)?(?:什麼|甚麼|何|如何|怎樣|怎麼樣)?的?[呢嗎啊呀]?")
RULE, MODEL = "rule", "gemma"          # who read the people: the cue rule, or the reading step's model
_NO_UNITS: frozenset[str] = frozenset()
_ONE_SEX_OF_SIBLING = re.compile(r"哥|姊姊|姐姐|妹妹|妹子|弟弟|兄長")


@dataclass(frozen=True)
class KinCard:
    """A card (``text``), or why there is none (``skip_reason``); to_stats is what the response carries."""

    text: str | None = None
    seeds: tuple[str, ...] = ()            # the labels of the people asked about
    persons: tuple[str, ...] = ()          # their ids
    nodes: tuple[str, ...] = ()            # everyone the rows name
    names: tuple[str, ...] = ()            # their labels, aligned with nodes
    edges: tuple[tuple[str, ...], ...] = ()   # (from, type, to, verse key)
    hops: int = 0
    lines: int = 0
    evidence: tuple[str, ...] = ()         # the verse keys the rows cite
    passages: tuple[str, ...] = ()         # the passages holding them
    n_cypher: int = 0
    ms: float = 0.0
    skip_reason: str | None = None
    read_by: str = RULE                    # RULE, or MODEL for a card of the people kin_read named
    read_ms: float = 0.0                   # how long the reading step's call took
    read: tuple[tuple[str, str | None], ...] = ()     # the people it named, each with the verse that bore it out
    read_dropped: tuple[str, ...] = ()     # the names it gave that no verse bore out

    def to_stats(self) -> dict[str, Any]:
        return asdict(self)


def skipped(reason: str) -> KinCard:
    return KinCard(skip_reason=reason)


def from_stats(stats: Mapping[str, Any]) -> KinCard | None:
    """The card a request's stats carry, or None when it has none."""
    found = stats.get("kin_card")
    if not found or not found.get("text"):
        return None
    return KinCard(**{**found, **{k: tuple(found[k]) for k in (
        "seeds", "persons", "nodes", "names", "evidence", "passages", "read_dropped")},
        "edges": tuple(tuple(e) for e in found["edges"]), "read": tuple(tuple(r) for r in found["read"])})


@dataclass(frozen=True)
class _Edge:
    src: str
    kind: str
    dst: str
    role: str
    unit: str


@dataclass(frozen=True)
class _Path:
    nodes: tuple[tuple[str, str], ...]
    edges: tuple[_Edge, ...]


class _Row(NamedTuple):
    """A line of the card, the verse it cites, the edges it shows."""
    text: str
    unit: str | None = None
    edges: tuple[_Edge, ...] = ()


@dataclass
class _Found:
    """What a walk found and the card will say."""

    notes: list[str] = field(default_factory=list)
    paths: list[_Path] = field(default_factory=list)
    labels: dict[str, str] = field(default_factory=dict)
    asked: list[_Edge] = field(default_factory=list)     # what the cue walked to, shown first
    edges: list[_Edge] = field(default_factory=list)     # the steps of the paths
    rows: list[_Row] = field(default_factory=list)       # a same-name list
    conclude: bool = False                               # say what each path makes its two ends
    hops: int = 0

    @property
    def anything(self) -> bool:
        return bool(self.asked or self.edges)


# --- saying it ------------------------------------------------------------------------------------

def verse_ref(unit: str) -> str:
    """創世記 21:3, 歷代志上 16:12-13."""
    parsed = ids.parse(unit)
    verses = f"{parsed.verse}-{parsed.verse_end}" if parsed.verse_end else str(parsed.verse)
    return f"{books.get_book(parsed.book_id).name} {parsed.chapter}:{verses}"


def _relation(edge: _Edge, labels: Mapping[str, str]) -> str:
    a, b = labels[edge.src], labels[edge.dst]
    if edge.kind == SPOUSE:
        return f"{a} 與 {b} 是配偶"
    if edge.kind == SIBLING:
        return f"{a} 與 {b} 是兄弟姊妹"
    return f"{a} 是 {b} 的{'母親' if edge.role == ROLE_MOTHER else '父母之一'}"


def _step(edge: _Edge, here: str, labels: Mapping[str, str]) -> str:
    """One step of a path read from ``here``."""
    if edge.kind == PARENT and edge.dst == here:
        return f"{labels[here]} 是 {labels[edge.src]} 的子女"
    return _relation(edge, labels)


def _path_line(path: _Path, labels: Mapping[str, str]) -> str:
    here, steps = path.nodes[0][0], []
    for edge in path.edges:
        steps.append(_step(edge, here, labels))
        here = edge.dst if edge.src == here else edge.src
    return f"路徑：{'，'.join(steps)}（共 {len(path.edges)} 跳）"


def _who(person: Person) -> str:
    if person.parents:
        return f"這裡用 {person.parents[0][1]} 的子女那一筆（{verse_ref(person.parents[0][3])}）"
    return f"這裡用 {verse_ref(person.units[0])} 提到的那一筆" if person.units else "這裡用其中一筆"


def _notes(picked: Mapping[str, Person], found_of: Mapping[str, Sequence[Person]]) -> list[str]:
    notes = []
    for surface, person in picked.items():
        if len(found_of[surface]) > 1:
            notes.append(f"「{surface}」在親屬資料中有 {len(found_of[surface])} 筆"
                         f"（可能是同名的不同人，也可能是同一人分列），{_who(person)}。")
        if person.conflict:
            notes.append(f"「{surface}」的資料可能混入同名者。")
    return notes


def _fit(rows: Sequence[_Row]) -> tuple[list[str], list[_Row]]:
    """The lines and rows that fit ``kin_card_max_rows`` and ``kin_card_max_chars``; what does not fit is
    said, so a list that was cut does not read as everything there is."""
    shown = list(rows[:settings.kin_card_max_rows])
    if len(rows) > len(shown):
        shown = shown[:-1]
    while True:
        cut = len(rows) - len(shown)
        lines = [*(row.text for row in shown), *([f"另有 {cut} 條關係未列"] if cut else [])]
        if len("\n".join([HEADER, *lines])) <= settings.kin_card_max_chars or not shown:
            return lines, shown
        shown = shown[:-1]


def _edge_rows(found: _Found) -> list[_Row]:
    """What the cue walked to, then the steps of the paths; rows that would read the same (two Persons of one
    name) are one."""
    rows: dict[str, _Row] = {}
    for edge in (*found.asked, *found.edges):
        said = _relation(edge, found.labels)
        rows.setdefault(said, _Row(f"{said}（{verse_ref(edge.unit)}）", edge.unit, (edge,)))
    return list(rows.values())


def _split(path: _Path) -> bool:
    """Whether the path passes two records that may be one person: one label, or one holding the other's.
    Two it joins by an edge are two people (巴拉但 and his son 米羅達‧巴拉但)."""
    names = [set(label.split(_NAME_PARTS)) for _, label in path.nodes]
    return any(names[i] & names[j] for i, j in combinations(range(len(names)), 2) if j - i > 1)


def _unsaid(kinds: set[tuple[str, ...]]) -> bool:
    """Whether a pair's paths leave what the two are to each other unsaid: they may be one person under two
    names, or one path is lineal but for a marriage (利百加 to 雅各's son by way of 以撒, where the graph lacks
    her own child), and the other, as long, would speak of a farther kinship alone."""
    return _ONE_UNDER_TWO_NAMES <= kinds or any(kin_terms.lineal_but_for_a_marriage(steps) for steps in kinds)


def _conclusions(found: _Found) -> list[_Row]:
    """What each path makes its two ends to each other. Of a pair's paths that take the same steps, the one
    that knows most of mothers speaks; a split path says nothing, nor does a pair left ``_unsaid``."""
    if not found.conclude:
        return []
    spoken: dict[tuple, tuple[list[kin_terms.Step], _Path]] = {}
    for path in found.paths:
        if _split(path):
            continue
        first, last = path.nodes[0][0], path.nodes[-1][0]
        steps = kin_terms.steps_of(first, [(e.src, e.kind, e.dst, e.role) for e in path.edges])
        key = (first, last, tuple(step.kind for step in steps))
        if key not in spoken or kin_terms.mothers(steps) > kin_terms.mothers(spoken[key][0]):
            spoken[key] = (steps, path)
    taken: dict[tuple[str, str], set[tuple[str, ...]]] = {}
    for first, last, kinds in spoken:
        taken.setdefault((first, last), set()).add(kinds)
    said: dict[str, _Row] = {}
    for (first, last, _), (steps, path) in spoken.items():
        line = kin_terms.conclusion(path.nodes[0][1], path.nodes[-1][1], steps)
        if line and not _unsaid(taken[first, last]):
            said.setdefault(line, _Row(line, None, path.edges))
    return list(said.values())[:MAX_CONCLUSIONS]


def _render(people: Sequence[Person], found: _Found) -> KinCard:
    labels = found.labels
    lead = [*(_Row(note) for note in found.notes), *(_Row(_path_line(p, labels), None, p.edges) for p in found.paths)]
    lines, shown = _fit([*lead, *found.rows, *_edge_rows(found)])
    # on top of what the card has room for, right under the paths they read
    at = min(len(lead), len(shown))
    lines[at:at] = [row.text for row in _conclusions(found)]
    edges = list(dict.fromkeys(e for row in shown for e in row.edges))
    nodes = tuple(dict.fromkeys(n for e in edges for n in (e.src, e.dst)))
    evidence = dict.fromkeys(unit for row in shown for unit in (row.unit, *(e.unit for e in row.edges)) if unit)
    return KinCard(
        text="\n".join([HEADER, *lines]), seeds=tuple(dict.fromkeys(p.label for p in people)),
        persons=tuple(p.id for p in people), nodes=nodes, names=tuple(labels[n] for n in nodes),
        edges=tuple((e.src, e.kind, e.dst, e.unit) for e in edges), hops=found.hops, lines=len(lines),
        evidence=tuple(evidence))


# --- the walks ------------------------------------------------------------------------------------

def _path_of(row: Mapping[str, Any]) -> _Path:
    edges = tuple(_Edge(a, kind, b, role, units[0]) for a, kind, b, role, units in row["edges"])
    return _Path(tuple((n[0], n[1]) for n in row["nodes"]), edges)


def _note(found: _Found, paths: Iterable[_Path], into: list[_Edge]) -> None:
    seen = {(e.src, e.kind, e.dst) for e in (*found.asked, *found.edges)}
    for path in paths:
        found.labels.update(path.nodes)
        found.hops = max(found.hops, len(path.edges))
        for edge in path.edges:
            if (edge.src, edge.kind, edge.dst) not in seen:
                seen.add((edge.src, edge.kind, edge.dst))
                into.append(edge)


async def _pair_paths(people: Sequence[Person], reads: neo4j_db.Reads, found: _Found, whole: bool = False) -> None:
    """The shortest paths between each two of the people; ``whole``: only those that are not split."""
    for a, b in list(combinations(people, 2))[:MAX_PAIRS]:
        paths = [_path_of(r) for r in await reads("kin_path", x=a.id, y=b.id)]
        if whole:
            paths = [path for path in paths if not _split(path)]
        _note(found, paths, found.edges)
        found.paths += paths


def _plans(cue: Cue) -> list[tuple[str, dict[str, Any]]]:
    plans: list[tuple[str, dict[str, Any]]] = []
    if cue.up:
        plans.append(("kin_up", {"depth": cue.up}))
    if cue.down:
        plans.append(("kin_down", {"depth": cue.down}))
    if cue.side:
        plans.append(("kin_side", {"types": list(cue.side)}))
    return plans or [("kin_near", {})]


def _by_way_of(path: _Path, person: str, in_law: str) -> bool:
    """岳母 is reached through a spouse, 媳婦 through a child's: a brother one hop away says nothing of either."""
    first = path.edges[0]
    if in_law == SPOUSE_FIRST:
        return first.kind == SPOUSE
    return in_law == CHILD_FIRST and len(path.edges) == 2 and first.kind == PARENT and first.src == person \
        and path.edges[1].kind == SPOUSE


async def _walk_as_asked(walkers: Sequence[tuple[Person, Cue]], reads: neo4j_db.Reads, found: _Found) -> None:
    for person, cue in walkers[:MAX_WALKERS]:
        for name, params in _plans(cue):
            paths = [_path_of(r) for r in await reads(name, x=person.id, **params)]
            if cue.in_law:
                paths = [p for p in paths if _by_way_of(p, person.id, cue.in_law)]
            _note(found, paths, found.asked)


def _same_name(ends: Sequence[End], people_of: Mapping[str, Sequence[Person]], found: _Found) -> None:
    for end in ends:
        people = people_of.get(end.surface, ())
        if not people:
            continue
        found.notes.append(f"「{end.surface}」在親屬資料中共 {len(people)} 筆"
                           "（只收有親屬記載的人，同一人可能分列），以下列出各筆的父母。")
        for k, person in enumerate(people, 1):
            found.labels.update({person.id: person.label, **{p[0]: p[1] for p in person.parents}})
            found.rows += _same_name_rows(person, k)
            if person.parents:
                found.hops = max(found.hops, 1)


def _same_name_rows(person: Person, k: int) -> list[_Row]:
    """One row per parent, each with its verse."""
    if person.parents:
        return [_Row(f"{person.label}（{k}）：{label} 的子女（{verse_ref(unit)}）", unit,
                     (_Edge(pid, PARENT, person.id, role, unit),)) for pid, label, role, unit in person.parents]
    unit = person.units[0] if person.units else None
    where = f"（{verse_ref(unit)}）" if unit else ""
    return [_Row(f"{person.label}（{k}）：未整理到父母{where}", unit)]


async def _passages(evidence: Sequence[str], reads: neo4j_db.Reads) -> tuple[str, ...]:
    rows = await reads("unit_passages", units=list(evidence)) if evidence else []
    return tuple(dict.fromkeys(row["passage"] for unit in evidence for row in rows if row["unit"] == unit))


async def _same_name_card(ends: Sequence[End], people_of: Mapping[str, Sequence[Person]], reads: neo4j_db.Reads,
                          with_evidence: bool) -> KinCard:
    found = _Found()
    _same_name(ends, people_of, found)
    if not any(row.edges for row in found.rows):
        return KinCard(skip_reason=NO_EDGE)
    card = _render([p for end in ends for p in people_of.get(end.surface, ())], found)
    return replace(card, passages=await _passages(card.evidence, reads) if with_evidence else ())


async def _picked(people_of: Mapping[str, Sequence[Person]], units: frozenset[str],
                  reads: neo4j_db.Reads) -> tuple[dict[str, Person], kin_people.Pair | None]:
    """Who each name means, and the pair a path between two names chose, if one did."""
    if len(people_of) == 2:
        (first, a_side), (second, b_side) = people_of.items()
        pair = await kin_people.best_pair(a_side, b_side, units, reads)
        if pair:
            return {first: pair.first, second: pair.second}, pair
    return {surface: kin_people.pick(people, units) for surface, people in people_of.items()}, None


def _walkers(question: Question, picked: Mapping[str, Person]) -> list[tuple[Person, Cue]]:
    walkers = []
    for end in question.ends:
        cue = question.cue_of(end)
        if cue is not None and end.surface in picked:
            walkers.append((picked[end.surface], cue))
    return list({person.id: (person, cue) for person, cue in walkers}.values())


async def _card(question_text: str, pool: Sequence[Mapping[str, Any]],
                lexicon: RoutingLexicon, reads: neo4j_db.Reads, conclude: bool) -> KinCard:
    question = kin_people.read_question(question_text, lexicon)
    cue = question.reading.cue
    if cue is None:
        return KinCard(skip_reason=NO_CUE)
    found_of = await kin_people.candidates(question.ends, reads) if question.ends else {}
    if not found_of:
        return KinCard(skip_reason=NO_PERSON)
    if cue.same_name:
        return await _same_name_card(question.ends, found_of, reads, with_evidence=True)
    people_of = kin_people.narrowed(question, found_of)
    if not people_of:
        return KinCard(skip_reason=NO_PERSON)
    units = kin_people.pool_units(pool)
    picked, pair = await _picked(people_of, units, reads)
    if pair is None:
        open_ends = [end for end in question.ends if question.cue_of(end) and end.surface in people_of
                     and not kin_people.settled(people_of[end.surface], units)]
        if open_ends:
            return await _same_name_card(open_ends, people_of, reads, with_evidence=False)
    return await _picked_card(question, picked, found_of, reads, conclude and not (pair and pair.contested))


def _asks_of_two(question: Question) -> bool:
    """Whether all the question asks is how the two people it names are related: two names, no kinship word
    to walk by, and its last 關係 said right after the two (掃羅和大衛的關係破裂之後，…那位王子和那位公主是什麼
    關係 asks about two others; so does 掃羅和大衛的那位摯友是什麼關係), with nothing before them that says
    which of a name is meant (先知拿單和大衛), and no book or name written besides, in any clause. The whole
    question is read, not the asking clause alone: what says which of a name is meant may stand in a clause
    of its own (身為先知，拿單和大衛是什麼關係) or after the 關係 (…是什麼關係？我是說那位先知), so all that
    stands before the two names is a lead and all that follows the 關係 is the asking."""
    if len(question.ends) != 2 or question.reading.of_name:
        return False
    # the two names, once each, are all the question names: a book, or a name written again, says which is meant
    names = [hit for hit in question.hits if kin_people.is_person(question.text, hit, question.hits)]
    if len(names) != 2 or question.masked.count(kin_cues.MASK) != sum(hit.end - hit.start for hit in names):
        return False
    whole = _CLAUSE_BREAKS.sub("", question.masked)
    return any(_ASKING_LEAD.fullmatch(whole, 0, found.start()) and _ASKING_TAIL.fullmatch(whole, found.end())
               for found in _TWO_AND_RELATION.finditer(whole))


async def _picked_card(question: Question, picked: Mapping[str, Person], found_of: Mapping[str, Sequence[Person]],
                       reads: neo4j_db.Reads, conclude: bool) -> KinCard:
    people = list({p.id: p for p in picked.values()}.values())
    walkers = _walkers(question, picked)
    # the pair the path joins is the pair that is asked
    found = _Found(notes=_notes(picked, found_of), conclude=conclude and len(people) == 2 and _asks_of_two(question))
    if len(people) >= 2:
        await _pair_paths(people, reads, found)
    await _walk_as_asked(walkers, reads, found)
    if not found.anything:
        return KinCard(skip_reason=NO_EDGE)
    if _ONE_SEX_OF_SIBLING.search(question.masked) and any(e.kind == SIBLING for e in (*found.asked, *found.edges)):
        found.notes.append(SIBLING_NOTE)
    card = _render(people, found)
    return replace(card, passages=await _passages(card.evidence, reads))


async def build(question: str, pool: Sequence[Mapping[str, Any]],
                lexicon: RoutingLexicon, build_id: str, conclude: bool = False) -> KinCard:
    """The card of a question ``wants`` said asks about kinship, or why there is none; Neo4j not
    answering is one such reason, and whatever was found before it is dropped."""
    started = time.perf_counter()
    reads = neo4j_db.Reads(build_id)
    try:
        card = await _card(question, pool, lexicon, reads, conclude)
    except neo4j_db.Skipped as exc:
        card = KinCard(skip_reason=exc.reason)
    return replace(card, n_cypher=reads.n, ms=round((time.perf_counter() - started) * 1000, 2))


# --- the people the reading step named --------------------------------------------------------------

async def _pinned(people: Sequence[Person], unit: str, reads: neo4j_db.Reads) -> list[Person]:
    """Whom a verse leaves of a name: the people it mentions and, with each, its records listed apart."""
    held = kin_people.held(people, unit)
    maybe = [p for p in people if any(kin_people.may_be_listed_apart(p, h) for h in held)]
    if not maybe:
        return held
    above = await kin_people.parents_above([*held, *maybe], reads)
    return [p for p in people if p in held or any(kin_people.listed_apart(p, h, above) for h in held)]


async def _meant(question: Question, written: End | None, people: Sequence[Person], named: Named,
                 of_a_pair: bool, reads: neo4j_db.Reads) -> list[Person]:
    """Whom a name means. A person only described is whoever the verse holds; with a verse that holds no
    one, a name of one record stays open for a pair, to be listed as borne out by the name alone. A name
    the question writes is read as the rules read one, and narrowed to the verse when it holds one."""
    if named.unit is None:         # the question writes the name; where the lexicon does not read it, nothing speaks
        return kin_people.qualified(question, written, people) if written else list(people)
    pinned = await _pinned(people, named.unit, reads)
    if written is None:
        return pinned or (list(people) if of_a_pair and len(people) == 1 else [])
    left = kin_people.qualified(question, written, people, by_a_verse=bool(pinned))
    return [p for p in pinned if p in left] if pinned else left


class _People(NamedTuple):
    """The people the reading step named, as the graph has them."""

    ends: list[End]
    found_of: dict[str, list[Person]]      # everyone of each name
    open_of: dict[str, list[Person]]       # those the question and the verse leave; a name with no one left is not there
    unborne: dict[str, str]                # a described name left open though no one of it holds its verse: the verse
    unheld: bool                           # such a verse left a name with no one
    versed: bool                           # the reading step gave a verse for every one of the names


async def _borne_by_kin(left: Sequence[Person], unit: str, pool: Sequence[Mapping[str, Any]],
                        found_of: Mapping[str, Sequence[Person]], lexicon: RoutingLexicon,
                        reads: neo4j_db.Reads) -> bool:
    """Whether a verse the one record of a name does not hold still bears it out: it writes, as a person,
    someone the graph has within two steps of that record (米利暗 beside 亞倫 and 摩西 at Numbers 12:1). The
    name written must be that someone's and no one else's: the only record of its name, or, of several, one
    that holds the verse. A namesake listed beside the name bears no one out, nor does a people's name.
    ``found_of``: the people of the names already looked up, which are not asked for again."""
    if len(left) != 1:
        return False
    text = next((v.text for result in pool for v in kin_read.verses_of(result) if v.unit == unit), None)
    if text is None:
        return False
    near: dict[str, set[str]] = {}
    for row in await reads("kin_near", x=left[0].id):
        for kin, label in row["nodes"][1:]:
            near.setdefault(label, set()).add(kin)
    written = {label: kin_people.end_of_name(label, lexicon) for label in sorted(near)
               if kin_read.writes(label, text, lexicon)}
    if not written:
        return False
    unknown = [end for end in written.values() if end.surface not in found_of]
    people_of = {**found_of, **(await kin_people.candidates(unknown, reads) if unknown else {})}
    for label, end in written.items():
        people = people_of.get(end.surface, ())
        meant = people if len(people) == 1 else kin_people.held(people, unit)
        if any(person.id in near[label] for person in meant):
            return True
    return False


async def _named_people(question: Question, named: Sequence[Named], pool: Sequence[Mapping[str, Any]],
                        lexicon: RoutingLexicon, reads: neo4j_db.Reads) -> _People:
    ends = [kin_people.end_of_name(n.surface, lexicon) for n in named]
    found_of = await kin_people.candidates(ends, reads)
    open_of, unborne, unheld = {}, {}, False
    for end, n in zip(ends, named):
        people = found_of.get(end.surface, ())
        in_question = kin_people.written(question, end)
        left = await _meant(question, in_question, people, n, len(named) == 2, reads)
        no_one_holds = (bool(people) and n.unit is not None
                        and not kin_people.held(people, n.unit))
        if left:
            open_of[end.surface] = left
            if no_one_holds and not await _borne_by_kin(left, n.unit, pool, found_of, lexicon, reads):
                unborne[end.surface] = n.unit
        elif no_one_holds and in_question is None:
            unheld = True
    return _People(ends, found_of, open_of, unborne, unheld, all(n.unit is not None for n in named))


async def _pair(a_side: Sequence[Person], b_side: Sequence[Person], units: frozenset[str],
                reads: neo4j_db.Reads) -> kin_people.Pair | None:
    """The two people meant: the only pair there is, else the pair with the shortest path."""
    most = kin_people.MAX_PAIR_CANDIDATES
    pairs = [(a, b) for a in a_side[:most] for b in b_side[:most] if a.id != b.id]
    if len(pairs) == 1:
        return kin_people.Pair(*pairs[0])
    return await kin_people.best_pair(a_side, b_side, units, reads)


def _through_a_mother(path: _Path, person: str, cue: Cue) -> bool:
    """外祖父: the first step up is to a mother. 外孫: the grandchild's parent is a mother."""
    if cue.up and len(path.edges) >= 2:
        return path.edges[0].dst == person and path.edges[0].role == ROLE_MOTHER
    if cue.down and len(path.edges) >= 2:
        return path.edges[1].role == ROLE_MOTHER
    return False


def _unborne_note(surface: str, unit: str, records: int) -> str:
    if records == 1:
        return (f"「{surface}」在親屬資料中只有一筆，{verse_ref(unit)} 不在這一筆整理到的經文裡；"
                f"是不是同一個人，請依經文判斷。")
    return (f"「{surface}」在親屬資料中的 {records} 筆，整理到的經文都不含 {verse_ref(unit)}；"
            f"是不是其中一人，請依經文判斷。")


async def _relation_card(named: _People, units: frozenset[str], reads: neo4j_db.Reads) -> KinCard:
    """How the two are related. Nothing is concluded of a pair with a rival, nor of a person only the name
    bears out, nor of a name read with no verse (那位牧童和先知拿單: no passage says which 拿單, and the
    shortest path took the son of 大衛): the path is listed, and who it is of is left to the passages."""
    (a, b) = named.ends
    pair = await _pair(named.open_of[a.surface], named.open_of[b.surface], units, reads)
    if pair is None:
        return KinCard(skip_reason=NO_EDGE)
    two = (pair.first, pair.second)
    notes = [*_notes({a.surface: pair.first, b.surface: pair.second}, named.found_of),
             *(_unborne_note(surface, unit, len(named.found_of[surface])) for surface, unit in named.unborne.items())]
    found = _Found(notes=notes, conclude=not pair.contested and not named.unborne and named.versed)
    await _pair_paths(two, reads, found, whole=True)
    return _render(two, found) if found.paths else KinCard(skip_reason=NO_EDGE)


async def _relative_card(question: Question, end: End, found_of: Mapping[str, Sequence[Person]],
                         people: Sequence[Person], cue: Cue, maternal: bool, units: frozenset[str],
                         reads: neo4j_db.Reads) -> KinCard:
    # only the verse settles a name here, not the pool, and not who happens to have the edge asked for
    if not kin_people.settled(people, _NO_UNITS):
        return KinCard(skip_reason=NO_PERSON)
    people = kin_people.with_the_edge(people, cue)
    # the most mentioned may have no such edge and so no rival; those left with it may still be two people
    if not kin_people.settled(people, _NO_UNITS):
        return KinCard(skip_reason=NO_PERSON)
    person = kin_people.pick(people, units)
    found = _Found(notes=_notes({end.surface: person}, found_of))
    for name, params in _plans(cue):
        paths = [_path_of(r) for r in await reads(name, x=person.id, **params)]
        if cue.in_law:
            paths = [p for p in paths if _by_way_of(p, person.id, cue.in_law)]
        if maternal:
            paths = [p for p in paths if _through_a_mother(p, person.id, cue)]
        _note(found, paths, found.asked)
    if not found.anything:
        return KinCard(skip_reason=NO_EDGE)
    if _ONE_SEX_OF_SIBLING.search(question.masked) and any(e.kind == SIBLING for e in found.asked):
        found.notes.append(SIBLING_NOTE)
    return _render([person], found)


async def _read_card(question_text: str, named: Sequence[Named], cue: Cue | None, maternal: bool,
                     pool: Sequence[Mapping[str, Any]], lexicon: RoutingLexicon, reads: neo4j_db.Reads) -> KinCard:
    question = kin_people.read_question(question_text, lexicon)
    people = await _named_people(question, named, pool, lexicon, reads)
    ends = people.ends
    if len({end.surface for end in ends}) != len(ends):
        return KinCard(skip_reason=NO_PERSON)
    if any(end.surface not in people.open_of for end in ends):
        return KinCard(skip_reason=UNHELD if people.unheld else NO_PERSON)
    units = kin_people.pool_units(pool)
    if len(ends) == 2:
        return await _relation_card(people, units, reads)
    if len(ends) == 1 and cue is not None:
        if people.unborne:         # one person alone: no path to another is listed for the passages to check
            return KinCard(skip_reason=UNHELD)
        return await _relative_card(question, ends[0], people.found_of, people.open_of[ends[0].surface], cue,
                                    maternal, units, reads)
    return KinCard(skip_reason=NO_CUE)


async def build_read(question: str, named: Sequence[Named], cue: Cue | None, maternal: bool,
                     pool: Sequence[Mapping[str, Any]], lexicon: RoutingLexicon, build_id: str) -> KinCard:
    """The card of the people the reading step named in ``question`` (two: their relation; one and a
    ``cue``: that relative), or why there is none. ``pool``: the passages the question is answered from."""
    started = time.perf_counter()
    reads = neo4j_db.Reads(build_id)
    try:
        card = await _read_card(question, named, cue, maternal, pool, lexicon, reads)
    except neo4j_db.Skipped as exc:
        card = KinCard(skip_reason=exc.reason)
    return replace(card, read_by=MODEL, n_cypher=reads.n, ms=round((time.perf_counter() - started) * 1000, 2))


def wants(question: str, lexicon: RoutingLexicon) -> bool:
    """Whether the question asks about kinship (the cue, and for 關係 alone two names): no Neo4j."""
    read = kin_people.read_question(question, lexicon)
    cue = read.reading.cue
    return cue is not None and kin_cues.takes(cue, len(read.ends))
