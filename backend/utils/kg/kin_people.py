"""Who a kinship question is about: the names it writes, the people each may be, who is meant.

A name can mean several people. A qualifier the table knows settles it (施洗約翰: 撒迦利亞's son), and one it
does not (亞利馬太的約翰) means none of those it knows of. Of two names, the pair with the shortest path between them
goes first, then the pool. Of one name, someone with the edge asked for goes before someone without, then
the person the candidate pool mentions most, then the one mentioned most. People with parents of different
names are said to be undecided unless the pool clearly holds one: the card then lists them all (``settled``).
A nation, a tribe or a place beside the person is no person (猶大王希西家, 便雅憫人掃羅).

A name the reading step gave (``utils.kg.kin_read``) comes with the verse that shows who is meant: the
people of the name that verse mentions (``held``), and with each of them the name's other records that are
the same person listed apart (``listed_apart``). One man is often several records (他拉 of Genesis and 他拉
of Luke 3): pinned to the Luke record alone, his son 哈蘭 was three hops away, and the card called a father
an uncle. A parent of the same name is not enough to say so: 約瑟 the son of 雅各 is two men, and the one
sold into Egypt had been given the wife of the other; their fathers' fathers (以撒, 馬但) tell them apart.

Two people chosen by the shortest path are ``contested`` when another pair of the two names, of people the
graph does not show to be the same, has a path too (約拿單 and 大衛: a nephew two hops away, the son of 掃羅
three): the card may still show the closest, but it is not said as a conclusion.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, NamedTuple, Sequence

from database import neo4j_db
from ragcommon import ids
from ragcommon.routing import MASK, Hit, RoutingLexicon
from utils.kg import kin_cues
from utils.kg.kin_cues import SIBLING, SPOUSE, Cue, Reading

_PERSON_KINDS = ("name", "dotless", "alias", "divine")
_A_PEOPLE_AFTER = ("人", "支派", "地", "國", "家", "族", "城")
_KINGDOM_BEFORE = "王"
_DESCRIBED_AFTER = "的"
# 施洗約翰: 約翰 the son of 撒迦利亞 (Luke 3:2); 加略人猶大: 猶大 the son of 西門 (John 6:71)
_QUALIFIERS = (("施洗的", "約翰", "撒迦利亞"), ("施洗", "約翰", "撒迦利亞"), ("加略人", "猶大", "西門"), ("加略的", "猶大", "西門"))
# 摩西的哥哥亞倫: read longest first, 哥亞 is a place and takes 亞倫's first character
_KIN_WORD = re.compile(r"哥哥|弟弟|兄弟|弟兄|姊姊|姐姐|妹妹|姊妹|妹子|父親|母親|兒子|女兒|妻子|丈夫|祖父|祖母|孫子|孫女|岳父|岳母")
_KIN_WORD_AFTER_OF = re.compile(rf"(?<=的)(?:{_KIN_WORD.pattern})")
# a one-character name the lexicon never reads (MIN_LEN): 閃的兒子
_ONE_CHARACTER = re.compile(r"(?:^|(?<=[，。？！、；：和與及]))([一-鿿])的")
_NO_ONE_CHARACTER_NAME = frozenset("他她你我誰其祂牠它神主王人父母子女兒妻夫兄弟姊妹哥祖孫這那此某彼")
_MIN_OVERLAP = 3
_CLEAR_RATIO = 2
MAX_PAIR_CANDIDATES = 16        # 亞撒利雅 is eighteen people, 約拿單 twelve, the most mentioned first


@dataclass(frozen=True)
class Person:
    id: str
    label: str
    mentions: int
    conflict: bool
    units: tuple[str, ...]
    parents: tuple[tuple[str, str, str, str], ...]     # (id, label, role, first verse), fathers first
    children: int
    spouses: int
    siblings: int


@dataclass(frozen=True)
class End:
    """A name the question writes, and where."""

    surface: str
    lookups: tuple[str, ...]
    start: int
    end: int


@dataclass(frozen=True)
class Named:
    """A person the reading step named: the name, and the verse that shows who is meant (None: the question
    itself writes the name)."""

    surface: str
    unit: str | None = None


@dataclass(frozen=True)
class Question:
    text: str
    masked: str
    reading: Reading
    ends: tuple[End, ...]
    hits: tuple[Hit, ...] = ()         # every name the lexicon read, a place or a people too

    def cue_of(self, end: End) -> Cue | None:
        return self.reading.of(end.end)


def _one_character_hits(question: str, taken: Sequence[Hit]) -> list[Hit]:
    out = []
    for found in _ONE_CHARACTER.finditer(question):
        at = found.start(1)
        if (found.group(1) not in _NO_ONE_CHARACTER_NAME and kin_cues.word_at(question, found.end()) is not None
                and not any(h.start <= at < h.end for h in taken)):
            out.append(Hit(found.group(1), at, at + 1, "name", ()))
    return out


def names_read(question: str, lexicon: RoutingLexicon) -> list[Hit]:
    """The lexicon's names with the kinship words blanked out first, and the one-character names."""
    blanked = _KIN_WORD_AFTER_OF.sub(lambda m: MASK * len(m.group()), question)
    hits = lexicon.match(blanked)
    return sorted([*hits, *_one_character_hits(question, hits)], key=lambda h: h.start)


def _is_a_people(question: str, hit: Hit, hits: Sequence[Hit]) -> bool:
    after = question[hit.end:]
    if after.startswith(_A_PEOPLE_AFTER):
        return True
    return after.startswith(_KINGDOM_BEFORE) and any(h.start == hit.end + len(_KINGDOM_BEFORE) for h in hits)


def reads_as_a_people(text: str, end: int) -> bool:
    """Whether what follows a name ending at ``end`` makes it a nation, a tribe or a place (猶大人)."""
    return text.startswith(_A_PEOPLE_AFTER, end)


def is_person(text: str, hit: Hit, hits: Sequence[Hit]) -> bool:
    """Whether a name the lexicon read in ``text`` is a person's there, not a people's or a kingdom's."""
    return hit.kind in _PERSON_KINDS and not _is_a_people(text, hit, hits)


def _end_of(hit: Hit) -> End:
    lookups = tuple(dict.fromkeys([hit.surface, *(t.label for t in hit.targets)]))
    return End(hit.surface, lookups, hit.start, hit.end)


def ends_of(question: str, hits: Sequence[Hit]) -> tuple[End, ...]:
    """The names the question writes."""
    found = [_end_of(h) for h in hits if is_person(question, h, hits)]
    unique: dict[str, End] = {}
    for end in found:
        unique.setdefault(end.surface, end)
    return tuple(unique.values())


def read_question(question: str, lexicon: RoutingLexicon) -> Question:
    hits = names_read(question, lexicon)
    masked = kin_cues.masked(question, hits, lexicon)
    return Question(question, masked, kin_cues.reading(masked), ends_of(question, hits), tuple(hits))


def without_kin_words(text: str) -> str:
    """A verse with its kinship words masked, so that 你哥哥亞倫 reads 亞倫 and not the place 哥亞."""
    return _KIN_WORD.sub(lambda word: MASK * len(word.group()), text)


def written(question: Question, name: End) -> End | None:
    """Where the question writes the name as a person's, if it does, under this spelling or another the
    lexicon holds for the same name (流便 for 呂便, 西門彼得 for 西門‧彼得): 拿單 is not written in 約拿單, nor
    雅各 in 雅各書. Two names the lexicon holds apart are not one here, though the graph knows them as one
    person (亞伯蘭 and 亞伯拉罕, 彼得 and 西門‧彼得)."""
    same = set(name.lookups)
    return next((end for end in question.ends if end.surface == name.surface or same & set(end.lookups)), None)


def _person(row: Mapping[str, Any]) -> Person:
    parents = tuple(sorted(((p[0], p[1], p[2], p[3][0]) for p in row["parents"]), key=lambda p: (p[2] == "M", p[0])))
    return Person(row["id"], row["label"], row["mentions"], bool(row["kin_conflict"]), tuple(row["units"]), parents,
                  row["children"], row["spouses"], row["siblings"])


async def candidates(ends: Sequence[End], reads: neo4j_db.Reads) -> dict[str, list[Person]]:
    """Each end's people: everyone whose surfaces hold one of its spellings."""
    lookups = list(dict.fromkeys(s for end in ends for s in end.lookups))
    rows = await reads("kin_persons", surfaces=lookups)
    by_surface: dict[str, dict[str, Person]] = {}
    for row in rows:
        by_surface.setdefault(row["surface"], {})[row["id"]] = _person(row)
    found = {}
    for end in ends:
        people = {pid: p for s in end.lookups for pid, p in by_surface.get(s, {}).items()}
        if people:
            found[end.surface] = sorted(people.values(), key=lambda p: (-p.mentions, p.id))
    return found


def qualified(question: Question, end: End, people: Sequence[Person], by_a_verse: bool = False) -> list[Person]:
    """The people left once what is written right before the name has spoken. ``by_a_verse``: a verse is
    still to say who is meant, so a description before the name (在那裏作祭司的約拿單) is left to it, and
    only a name before it (亞利馬太的約瑟) says it is someone else."""
    before = question.text[:end.start]
    for qualifier, name, parent in _QUALIFIERS:
        if end.surface == name and before.endswith(qualifier):
            return [p for p in people if any(x[1] == parent for x in p.parents)]
    if len(people) > 1 and before.endswith(_DESCRIBED_AFTER):
        after_a_name = any(hit.end == end.start - len(_DESCRIBED_AFTER) for hit in question.hits)
        return list(people) if by_a_verse and not after_a_name else []
    return list(people)


def with_the_edge(people: Sequence[Person], cue: Cue | None) -> list[Person]:
    """Those with the edge asked for, if any has it."""
    if cue is None:
        return list(people)
    kept = [p for p in people if (cue.up and p.parents) or (cue.down and p.children) or cue.near
            or (SPOUSE in cue.side and p.spouses) or (SIBLING in cue.side and p.siblings)]
    return kept or list(people)


def narrowed(question: Question, found: Mapping[str, Sequence[Person]]) -> dict[str, list[Person]]:
    """Each end's people once its qualifier and its cue have spoken; an end with no one left is gone."""
    out = {}
    for end in question.ends:
        people = with_the_edge(qualified(question, end, found.get(end.surface, ())), question.cue_of(end))
        if people:
            out[end.surface] = people
    return out


def _overlap(person: Person, units: frozenset[str]) -> int:
    return len(units & set(person.units))


def pick(people: Sequence[Person], units: frozenset[str]) -> Person:
    return min(people, key=lambda p: (-_overlap(p, units), -p.mentions, p.id))


def _parent_names(person: Person) -> set[str]:
    return {x[1] for x in person.parents}


def _apart(one: Person, other: Person) -> bool:
    """Two records the graph can tell apart: both have parents, and none of the same name."""
    a, b = _parent_names(one), _parent_names(other)
    return bool(a and b and not a & b)


def settled(people: Sequence[Person], units: frozenset[str]) -> bool:
    """Can a person be told from the others of the name with other parents? The pool must clearly hold one."""
    best = pick(people, units)
    rivals = [p for p in people if _apart(best, p)]
    if not rivals:
        return True
    return (_overlap(best, units) >= _MIN_OVERLAP
            and _overlap(best, units) >= _CLEAR_RATIO * max(_overlap(r, units) for r in rivals))


class Pair(NamedTuple):
    first: Person
    second: Person
    contested: bool = False      # another pair of the two names, not shown to be the same people, has a path


def _may_be_another(one: Person, other: Person) -> bool:
    return one.id != other.id and not _parent_names(one) & _parent_names(other)


async def best_pair(first: Sequence[Person], second: Sequence[Person], units: frozenset[str],
                    reads: neo4j_db.Reads) -> Pair | None:
    """The two people of two names with the shortest path, the pool breaking ties; None: no path, or nothing to
    choose among."""
    a_side, b_side = first[:MAX_PAIR_CANDIDATES], second[:MAX_PAIR_CANDIDATES]
    pairs = [[a.id, b.id] for a in a_side for b in b_side if a.id != b.id]
    if len(pairs) < 2:
        return None
    rows = await reads("kin_pair_hops", pairs=pairs)
    if not rows:
        return None
    by_id = {p.id: p for p in (*a_side, *b_side)}

    def rank(row: Mapping[str, Any]) -> tuple:
        a, b = by_id[row["x"]], by_id[row["y"]]
        return (row["hops"], -_overlap(a, units) - _overlap(b, units), -a.mentions - b.mentions, a.id, b.id)
    best = min(rows, key=rank)
    a, b = by_id[best["x"]], by_id[best["y"]]
    contested = any(_may_be_another(a, by_id[r["x"]]) or _may_be_another(b, by_id[r["y"]]) for r in rows)
    return Pair(a, b, contested)


def pool_units(pool: Iterable[Mapping[str, Any]]) -> frozenset[str]:
    return frozenset(ref["unit_key"] for c in pool for ref in c.get("unit_refs") or () if ref.get("unit_key"))


def end_of_name(name: str, lexicon: RoutingLexicon) -> End:
    """A read name as an end: its own spelling, and the lexicon's when the lexicon knows the whole name."""
    whole = [h for h in lexicon.match(name) if h.start == 0 and h.end == len(name) and h.kind in _PERSON_KINDS]
    return _end_of(whole[0]) if whole else End(name, (name,), 0, len(name))


def _mentions(person: Person, unit: str) -> bool:
    """Whether one of the person's mention units is the verse, or holds it (a merged unit, or a merged verse)."""
    want = ids.parse(unit)
    for key in person.units:
        have = ids.parse(key)
        if (have.book_id, have.chapter) == (want.book_id, want.chapter) and \
                have.verse <= (want.verse_end or want.verse) and (have.verse_end or have.verse) >= want.verse:
            return True
    return False


def held(people: Sequence[Person], unit: str) -> list[Person]:
    """The people of a name that a verse mentions."""
    return [p for p in people if _mentions(p, unit)]


def may_be_listed_apart(one: Person, other: Person) -> bool:
    """Two records of a name with a parent of one name: one person listed apart, or two with such fathers."""
    return one.id != other.id and bool(_parent_names(one) & _parent_names(other))


async def parents_above(people: Sequence[Person], reads: neo4j_db.Reads) -> dict[str, frozenset[str]]:
    """The names of the parents of each of the people's parents, by that parent's id."""
    labels = sorted({x[1] for p in people for x in p.parents})
    rows = await reads("kin_persons", surfaces=labels) if labels else []
    return {row["id"]: frozenset(x[1] for x in row["parents"]) for row in rows}


def listed_apart(one: Person, other: Person, above: Mapping[str, frozenset[str]]) -> bool:
    """Whether two records of a name are one person listed apart: a parent in common, or parents of one
    name whose own parents have a name in common. ``above``: ``parents_above``."""
    nobody: frozenset[str] = frozenset()
    return any(a[0] == b[0] or (a[1] == b[1] and above.get(a[0], nobody) & above.get(b[0], nobody))
               for a in one.parents for b in other.parents)
