"""A continuous genealogy is an ordered path, even if a name occurs in two generations."""
from __future__ import annotations

from dataclasses import dataclass
import re

from ragcommon import ids
from utils.kg import kin_people


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    relation: str
    unit: str


_COUNT = re.compile(r"請|沿[着著]|家譜|往[上下]|由近到遠|從|數|到|要|走|傳|第?幾代|按順序|說出|中間|每一代|的|"
                    r"名字|列出|兩人|之間|人|是|後人|逐一|各代|相隔|和|與|跟|按|照|裡|裏|中|[，、。？?,\s]")
_NAME = r"[一-鿿‧]{1,12}"
_UP = re.compile(rf"({_NAME})是({_NAME})的(兒子|女兒)")
_BIRTH = re.compile(rf"({_NAME})生了?({_NAME})")
_DOWN = re.compile(rf"({_NAME})的(兒子|女兒)是({_NAME})")


def _name(value, lexicon):
    # Only a bridge can be a single character. The full clause on both sides
    # must explicitly repeat it, and the two endpoints are lexicon hits.
    if len(value) == 1:
        return value not in "他她你我誰其祂牠它神主王人父母子女兒妻夫兄弟姊妹哥祖孫這那此某彼"
    hits = kin_people.names_read(value, lexicon)
    return len(hits) == 1 and hits[0].surface == value and kin_people.is_person(value, hits[0], hits)


def _link(clause, unit, lexicon):
    if m := _UP.fullmatch(clause):
        a, b, role = m.groups()
        up = True
    elif m := _DOWN.fullmatch(clause):
        a, role, b = m.groups()
        up = False
    elif m := _BIRTH.fullmatch(clause):
        a, b = m.groups()
        role, up = "子女", False
    else:
        return None
    if a != b and _name(a, lexicon) and _name(b, lexicon):
        return Edge(a, b, role, unit), up
    return None


def _chains(verses, lexicon):
    path = []
    up = False
    prior = None
    for loc, unit in sorted(((ids.parse(u), u) for u in verses),
                            key=lambda p: (p[0].book_id, p[0].chapter, p[0].verse)):
        if path and prior != (loc.book_id, loc.chapter, loc.verse):
            yield path, up
            path = []
        for clause, end in re.findall(r"([^；。]+)([；。]|$)", verses[unit]):
            link = _link(clause, unit, lexicon)
            if path and (not link or link[1] != up or path[-1].target != link[0].source):
                yield path, up
                path = []
            if link:
                edge, up = link
                path.append(edge)
            if path and end != "；":
                yield path, up
                path = []
        prior = loc.book_id, loc.chapter, (loc.verse_end or loc.verse) + 1
    if path:
        yield path, up


def series(q, names, verses, lexicon, question):
    # A list may be requested in the inverse order to the first question.
    from_parent = f"從{names[1]}的兒子起" in question
    if from_parent:
        q = re.sub(r"從\s+的兒子起", "", q)
    if from_parent and "第幾代後人" not in q:
        return
    if _COUNT.sub("", q).strip():
        return
    for path, up in _chains(verses, lexicon):
        nodes = [path[0].source, *(e.target for e in path)]
        if any(nodes.count(name) != 1 for name in names):
            continue
        start, end = map(nodes.index, names)
        upwards = (start < end) == up
        if ("往上" in q and not upwards) or ("往下" in q and upwards):
            continue
        if "第幾代後人" in q and not upwards:
            continue
        if from_parent:
            start, end = end, start
            upwards = False
        lo, hi = sorted((start, end))
        if not 2 <= hi - lo <= 10:
            continue
        distance = "零一兩三四五六七八九十"[hi - lo]
        line = nodes[lo:hi+1]
        chain = " → ".join(line if start < end else reversed(line))
        direction = "往上" if upwards else "往下"
        # The audit always records parent -> child, even for a reverse genealogy.
        proof = path[lo:hi]
        if up:
            proof = [Edge(e.target, e.source, e.relation, e.unit) for e in proof]
        yield f"{names[0]}和{names[1]}相隔{distance}代。{direction}依序為{chain}。", proof
