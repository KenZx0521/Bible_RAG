"""What a path between two people makes them to each other, said as far as the graph can tell.

A path is read from its first person, one step per edge: up to a parent, down to a child, across to a
sibling or to a spouse. The graph knows no one's sex and no elder from younger. A parent edge is 母親
when all its evidence writes a mother (role M) and 父母之一 otherwise, and SIBLING_OF is 兄弟姊妹. So a
relation names the kind of kin (祖父母或外祖父母, 堂、表兄弟姊妹) and leaves 堂 or 表, 伯 or 舅, 兄 or 弟 to
the passages; the conclusion line says so.

A sibling edge counts as one generation up and one down, so 父母的兄弟姊妹 is the same whether the graph
holds the grandparent or only the sibling edge. A path with a marriage in it has a term when it is one of
the common ones (配偶的父母, 兄弟姊妹的配偶), and two people with a child in common are said to have one. Any
other path (a sibling's sibling, a spouse's spouse, 父母之一的配偶的子女) has no term: read step by step it says
no more than the path already does, and reads as kin the two may not be, so it gets no conclusion.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import NamedTuple, Sequence

UP, DOWN, SIBLING, SPOUSE = "up", "down", "sibling", "spouse"
PARENT_OF, SIBLING_OF, SPOUSE_OF = "PARENT_OF", "SIBLING_OF", "SPOUSE_OF"
ROLE_MOTHER = "M"
LEFT_TO_THE_PASSAGES = "性別、長幼與堂表之分，資料沒有記載，請依經文判斷"

_ANCESTORS = {1: "父母之一", 2: "祖父母或外祖父母", 3: "曾祖父母輩", 4: "高祖父母輩"}
_DESCENDANTS = {1: "子女", 2: "孫輩", 3: "曾孫輩", 4: "玄孫輩"}
_SIBLINGS = "兄弟姊妹"
_FAR = "同一位祖先的後代"      # kin by blood with no term of their own; the conclusion line counts the generations
_SHARED_CHILD = "子女的父母之一"       # down, then up: the conclusion line says 有共同的子女
# (generations up, generations down) from the first person, by blood: what the last is to the first
_COLLATERAL = {
    (1, 1): _SIBLINGS,
    (2, 1): "父母的兄弟姊妹（伯、叔、姑、舅、姨這一輩）",
    (1, 2): "兄弟姊妹的子女（姪兒、姪女、外甥、外甥女這一輩）",
    (2, 2): "堂、表兄弟姊妹（兩人的父母是兄弟姊妹）",
    (3, 1): "祖父母輩的兄弟姊妹（伯祖、叔祖、舅公這一輩）",
    (1, 3): "兄弟姊妹的孫輩",
}
# paths with one marriage, written as their steps
_BY_MARRIAGE = {
    (SPOUSE,): "配偶",
    (SPOUSE, UP): "配偶的父母（岳父母或公婆）",
    (DOWN, SPOUSE): "子女的配偶（女婿或媳婦）",
    (SPOUSE, SIBLING): "配偶的兄弟姊妹",
    (SPOUSE, UP, DOWN): "配偶的兄弟姊妹",
    (SIBLING, SPOUSE): "兄弟姊妹的配偶",
    (UP, DOWN, SPOUSE): "兄弟姊妹的配偶",
}


@dataclass(frozen=True)
class Step:
    kind: str
    mother: bool = False      # an up or down step over a parent edge whose role is M


class Relation(NamedTuple):
    forward: str      # what the last person is to the first
    backward: str     # what the first person is to the last


def steps_of(start: str, edges: Sequence[tuple[str, str, str, str]]) -> list[Step]:
    """The steps of a path from ``start``; each edge is (from, type, to, role) and must touch the walker."""
    here, steps = start, []
    for src, kind, dst, role in edges:
        if here not in (src, dst):
            raise ValueError(f"edge {src}-{kind}-{dst} does not continue the path at {here}")
        if kind == PARENT_OF:
            steps.append(Step(UP if dst == here else DOWN, role == ROLE_MOTHER))
        elif kind == SIBLING_OF:
            steps.append(Step(SIBLING))
        elif kind == SPOUSE_OF:
            steps.append(Step(SPOUSE))
        else:
            raise ValueError(f"no kinship edge: {kind}")
        here = dst if src == here else src
    return steps


def _reversed(steps: Sequence[Step]) -> list[Step]:
    turned = {UP: DOWN, DOWN: UP}
    return [Step(turned.get(s.kind, s.kind), s.mother) for s in reversed(steps)]


def _generations(steps: Sequence[Step]) -> tuple[int, int] | None:
    """(up, down) of a path by blood: ups, at most one sibling step, then downs. None for any other path."""
    kinds = [s.kind for s in steps]
    ups = next((i for i, k in enumerate(kinds) if k != UP), len(kinds))
    rest = kinds[ups:]
    across = 1 if rest[:1] == [SIBLING] else 0
    downs = rest[across:]
    if any(k != DOWN for k in downs):
        return None
    return ups + across, len(downs) + across


def _ancestor(steps: Sequence[Step]) -> str:
    """The last person of an all-up path: 母親, 外祖母 when the edges write mothers."""
    n = len(steps)
    if n == 1:
        return "母親" if steps[0].mother else _ANCESTORS[1]
    if n == 2:
        through_mother, is_mother = steps[0].mother, steps[1].mother
        if through_mother:
            return "外祖母" if is_mother else "外祖父或外祖母"
        return "祖母或外祖母" if is_mother else _ANCESTORS[2]
    return f"{_ANCESTORS[n]}（往上第 {n} 代）" if n in _ANCESTORS else f"直系祖先（往上第 {n} 代）"


def _descendant(n: int) -> str:
    if n == 1:
        return _DESCENDANTS[1]
    return f"{_DESCENDANTS[n]}（往下第 {n} 代）" if n in _DESCENDANTS else f"直系後代（往下第 {n} 代）"


def generation_guide() -> str:
    """Arithmetic for a confirmed parent chain. This makes no claim about the people in a card."""
    lines = [f"{n} 代，{_ANCESTORS.get(n, '直系祖先')}，中間 {n - 1} 人" for n in range(1, 6)]
    return "\n".join(lines)


def verified_ancestor(roles: Sequence[str]) -> str | None:
    """Parent roles from child to ancestor. A generic P never supplies a missing role."""
    if len(roles) not in (2, 3) or any(role not in ("父", "母") for role in roles):
        return None
    prefix = "外" if roles[0] == "母" else ""
    if len(roles) == 2:
        return prefix + "祖" + roles[1]
    if roles[1] == "母":
        return prefix + "祖母的" + roles[2] + "親"
    return prefix + "曾祖" + roles[2]


def _forward(steps: Sequence[Step]) -> str | None:
    found = _generations(steps)
    if found is None:
        kinds = tuple(s.kind for s in steps)
        return _SHARED_CHILD if kinds == (DOWN, UP) else _BY_MARRIAGE.get(kinds)
    up, down = found
    if down == 0:
        return _ancestor(steps)
    if up == 0:
        return _descendant(down)
    return _COLLATERAL.get((up, down)) or _FAR


def relation(steps: Sequence[Step]) -> Relation | None:
    """What the two ends of a path are to each other; None for no path, and for a path with no term."""
    forward, backward = (_forward(steps), _forward(_reversed(steps))) if steps else (None, None)
    return Relation(forward, backward) if forward and backward else None


def conclusion(first: str, last: str, steps: Sequence[Step]) -> str | None:
    """The card's conclusion line for a path from ``first`` to ``last``."""
    found = relation(steps)
    if found is None:
        return None
    if found.forward == _FAR:
        up, down = _generations(steps)
        said = f"{first} 與 {last} 是{_FAR}：{first} 是那位祖先往下第 {up} 代，{last} 是往下第 {down} 代"
    elif found.forward == _SHARED_CHILD:
        said = f"{first} 與 {last} 有共同的子女"
    elif found.forward == found.backward:
        said = f"{first} 與 {last} 是{found.forward}"
    else:
        said = f"{last} 是 {first} 的{found.forward}；{first} 是 {last} 的{found.backward}"
    return f"結論：依上列關係，{said}。（{LEFT_TO_THE_PASSAGES}。）"


def mothers(steps: Sequence[Step]) -> int:
    """How many of the steps the graph knows to be to or from a mother."""
    return sum(s.mother for s in steps)


def lineal_but_for_a_marriage(kinds: Sequence[str]) -> bool:
    """Whether the steps go straight down, or straight up, but for one marriage on the way (配偶的子女的子女,
    父母之一的配偶): where the graph may only lack a parent edge, and the two be nearer kin than another path
    of the same length makes them. 配偶的父母 and 子女的配偶 are what they say."""
    kinds = list(kinds)
    if kinds.count(SPOUSE) != 1:
        return False
    at = kinds.index(SPOUSE)
    rest = kinds[:at] + kinds[at + 1:]
    down = at < len(kinds) - 1 and all(kind == DOWN for kind in rest)
    up = at > 0 and all(kind == UP for kind in rest)
    return bool(rest) and (down or up)
