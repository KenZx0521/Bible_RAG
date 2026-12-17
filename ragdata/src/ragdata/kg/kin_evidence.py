"""Build optional kinship evidence from the same text and token rows as the graph.

These functions do not change the graph schema or assign one Person's attributes to
everyone with the same name. A mention must be held by a single non-conflicting record.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Iterable, Mapping

from ragdata.kg.kin_extract import KinRow
from ragdata.kg.kin_tokens import Corpus
from ragdata.kg.person_signs import sexes

People = Mapping[str, Mapping]
Witnesses = Mapping[tuple[str, str], set[str]]


def witnesses(people: People) -> Witnesses:
    index = defaultdict(set)
    for pid, person in people.items():
        for name in person["surfaces"]:
            for unit in person["mention_units"]:
                index[unit, name].add(pid)
    return index


def resolve(index: Witnesses, people: People, unit: str, name: str) -> str | None:
    held = index.get((unit, name), ())
    if len(held) == 1:
        pid, = held
        if not people[pid]["kin_conflict"]:
            return pid
    return None


@dataclass(frozen=True)
class Role:
    sex: str
    units: tuple[str, ...]


def explicit_roles(c: Corpus, rows: Iterable[KinRow], people: People,
                   evidence: Mapping[tuple[str, str, str], tuple[str, ...]]) -> dict[str, Role]:
    """Keep a single local witness per signal. Keys in evidence are (src, relation, dst).

    Use the builder's interpretation of a token in this row only. A named child
    being someone's son tells us nothing about that parent's sex. Require both
    endpoints and an existing edge with the same source. Discard disagreements.
    """
    index = witnesses(people)
    by_person = defaultdict(dict)
    for row in rows:
        a = resolve(index, people, row.head_unit, row.head)
        b = resolve(index, people, row.tail_unit, row.tail)
        if not a or not b or a == b:
            continue
        src, dst = (a, b) if row.rel == "PARENT_OF" else sorted((a, b))
        if row.unit not in evidence.get((src, row.rel, dst), ()):
            continue
        targets = {(row.head_unit, row.head_index): a, (row.tail_unit, row.tail_index): b}
        units = tuple(dict.fromkeys((row.unit, row.head_unit, row.tail_unit)))
        women, men = sexes([row], c)
        # The identity builder recognises 女兒 followed directly by a name,
        # but not 女兒是. Keep this additional cue local to the evidence view.
        if (row.rel == "PARENT_OF" and row.head_unit == row.tail_unit and row.tail_index == row.head_index + 1
                and c.verse(row.head_unit).gap(row.head_index, row.tail_index) in ("的女兒是", "的長女是", "的次女是")):
            women = women | {(row.tail_unit, row.tail_index)}
        for sex, mentions in (("女", women), ("男", men)):
            for token in mentions:
                found = by_person[targets[token]]
                if sex not in found or len(units) < len(found[sex]):
                    found[sex] = units
    return {pid: Role(*next(iter(found.items()))) for pid, found in by_person.items() if len(found) == 1}


@dataclass(frozen=True)
class Claim:
    unit: str
    head: str
    tail: str
    relation: str
    rule: str
    head_sex: str = ""
    tail_sex: str = ""


_SON = re.compile(r"(?:的?[大小長次]兒?子|生長子)(?:名叫|是)?")
_MOTHER = re.compile(r"[^。？！：「」]{0,18}。他是[^。？！：「」]{1,18}人，他母親(?:是寡婦，)?名叫")
_WIFE = re.compile(r"[^。？！：「」]{0,20}(?:和|與|給)他(?:的)?妻子?")
_SONS = re.compile(r"所生的兒子[，、]?(?:是|就是|有)?$")


def named_claims(c: Corpus) -> Iterable[Claim]:
    """Local candidate relations. The caller must bind names to people and check conflicts."""
    for v in c.verses:
        # The recipient immediately before 為妻 is distinct from an earlier
        # intended recipient. Require an explicit daughter and a named groom.
        for i, x in enumerate(v.tokens):
            if i and v.gap(i - 1, i) == "的女兒":
                for y in v.tokens[i + 1:]:
                    if (re.fullmatch(r"[^。？！；：]*給了[^，。？！；：]+人", v.text[x.end:y.start])
                            and v.text[y.end:].startswith("為妻")):
                        yield Claim(v.unit_key, x.norm_key, y.norm_key, "S", "given_as_wife", "女", "男")
        for i, x in enumerate(v.tokens):
            if not v.text[:x.start].endswith("的兒子"):
                continue
            for y in v.tokens[i+1:]:
                if _MOTHER.fullmatch(v.text[x.end:y.start]):
                    yield Claim(v.unit_key, y.norm_key, x.norm_key, "P", "named_mother", head_sex="女")
        for i, (x, y) in enumerate(zip(v.tokens, v.tokens[1:])):
            if x.norm_key == y.norm_key:
                continue
            gap = v.text[x.end:y.start]
            if _SON.fullmatch(gap) and not v.text[y.end:].startswith(("之父", "的父", "之母", "的母")):
                yield Claim(v.unit_key, x.norm_key, y.norm_key, "P", "named_son", tail_sex="男")
            if i == 0 and x.start == 0 and _WIFE.fullmatch(gap):
                yield Claim(v.unit_key, x.norm_key, y.norm_key, "S", "named_wife", "男", "女")


def son_lists(c: Corpus) -> Iterable[tuple[str, str, str]]:
    """Children explicitly in a list of sons, stopping at the first clause boundary."""
    for v in c.verses:
        for i in range(1, len(v.tokens)):
            if _SONS.fullmatch(v.gap(i - 1, i)):
                for j in range(i, len(v.tokens)):
                    if j != i and v.gap(j - 1, j) not in ("、", "和", "與"):
                        break
                    yield v.unit_key, v.tokens[i-1].norm_key, v.tokens[j].norm_key
