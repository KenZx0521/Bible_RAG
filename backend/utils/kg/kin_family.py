"""Verify sibling and collateral paths against the verses cited by their edges."""

import re
from typing import NamedTuple

from database import neo4j_db, postgres
from ragcommon import ids
from ragcommon.routing import RoutingLexicon
from utils.kg import kin_people, kin_read, kin_terms
from utils.kg.kin_descriptions import NAME, Pair, Request
from utils.kg.kin_terms import DOWN, SIBLING, UP

_END = r"(?=[，、。；：和與]|$)"
_REVERSE = {"哥哥": "弟弟", "弟弟": "哥哥", "兄弟": "兄弟"}
_UNCLES = {
    1: {"哥哥": "伯父", "弟弟": "叔父", "兄弟": "父親的兄弟，長幼未明"},
    2: {"哥哥": "伯祖父", "弟弟": "叔祖父", "兄弟": "祖父的兄弟，長幼未明"},
}


class Proof(NamedTuple):
    path: dict
    witnesses: list[str]
    facts: list[tuple[str, str]]
    conclusion: str
    branch: tuple[str, str, str, str] | None = None  # second child's id, name, parent id, verse


async def supplement(verses: dict[str, str], units: list[str]) -> None:
    missing = [ids.parse(u) for u in dict.fromkeys(units) if u not in verses]
    if missing:
        slots = [ids.slot_key(p.book_id, p.chapter, p.verse) for p in missing]
        for piece in await postgres.verse_slots(slots):
            if piece.unit_key:
                verses[piece.unit_key] = piece.text


def _child(parent: str, child: str, text: str, lexicon: RoutingLexicon) -> str | None:
    """Read only the named parent's list. A later clause may name another family."""
    if not all(kin_read.writes(n, text, lexicon) for n in (parent, child)):
        return None
    p, c = re.escape(parent), re.escape(child)
    for word in ("兒子", "女兒"):
        if re.search(rf"{p}的{word}{c}(?:{_END}|(?=說：))|{c}是{p}的{word}{_END}", text):
            return word
        for found in re.finditer(rf"{p}(?:在{NAME}所生)?的{word}是([^，。；：]+)", text):
            if child in re.split("[、和與]", found[1]):
                return word
    return None


def _children_of(parent: str, child: str, refs: list[str], verses: dict[str, str],
                 lexicon: RoutingLexicon) -> dict[str, str]:
    """Retain agreeing witnesses only. Contradictions invalidate the entire edge."""
    found = {u: word for u in refs if u in verses and (word := _child(parent, child, verses[u], lexicon))}
    return found if len(set(found.values())) == 1 else {}


class ListedChild(NamedTuple):
    person: str
    parent: str
    unit: str


def _listed(name: str, candidates: list[kin_people.Person], verses: dict[str, str],
            lexicon: RoutingLexicon) -> list[ListedChild]:
    """A mention alone is insufficient. Require a unique record and its named parent in that verse."""
    found = []
    for unit, text in verses.items():
        if name not in text:
            continue
        held = kin_people.held(candidates, unit)
        if len(held) != 1 or held[0].conflict or held[0].label != name:
            continue
        for parent_id, parent, _, _ in held[0].parents:
            if _child(parent, name, text, lexicon):
                found.append(ListedChild(held[0].id, parent_id, unit))
    return found


def _family_matches(names: tuple[str, str], people: dict[str, list[kin_people.Person]],
                    verses: dict[str, str], lexicon: RoutingLexicon) -> list[tuple[ListedChild, ListedChild]]:
    if any(not 0 < len(people.get(n, ())) <= kin_people.MAX_PAIR_CANDIDATES for n in names):
        return []
    left, right = (_listed(n, people[n], verses, lexicon) for n in names)
    return [(x, y) for x in left for y in right
            if (x.unit == y.unit if x.parent == y.parent else x.unit.rsplit(".", 1)[0] == y.unit.rsplit(".", 1)[0])]


async def _cousins(path: dict, people: dict[str, list[kin_people.Person]], verses: dict[str, str],
                   lexicon: RoutingLexicon, reads: neo4j_db.Reads) -> Proof | None:
    """Require one chapter linking both sons to the same family and to their own sons."""
    nodes, names = zip(*path["nodes"])
    a, father, ancestor, uncle, b = names
    edges = path["edges"]
    parents = await kin_people.candidates([kin_people.end_of_name(n, lexicon) for n in (father, uncle)], reads)
    links = []
    for i, j, edge in ((0, 1, edges[0]), (1, 2, edges[1]), (3, 2, edges[2]), (4, 3, edges[3])):
        records = (people if i in (0, 4) else parents).get(names[i], [])
        found = _children_of(names[j], names[i], edge[4], verses, lexicon)
        if "兒子" not in found.values():
            return None
        units = []
        for unit in found:
            held = kin_people.held(records, unit)
            if len(held) != 1 or held[0].conflict or held[0].id != nodes[i]:
                continue
            if any(pid == nodes[j] and label == names[j] and role != kin_terms.ROLE_MOTHER
                   for pid, label, role, _ in held[0].parents):
                units.append(unit)
        links.append(units)
    for joint in links[1]:
        if joint not in links[2]:
            continue
        chapter = joint.rsplit(".", 1)[0]
        left, right = (next((u for u in links[i] if u.rsplit(".", 1)[0] == chapter
                            and [p.id for p in kin_people.held(parents[n], u)] == [pid]), None)
                       for i, n, pid in ((0, father, nodes[1]), (3, uncle, nodes[3])))
        if left and right:
            facts = [(f"{father}和{uncle}都是{ancestor}的兒子，兩人是兄弟。", joint),
                     (f"{a}是{father}的兒子。", left), (f"{b}是{uncle}的兒子。", right)]
            return Proof(path, [left, joint, joint, right], facts, f"{a}和{b}是堂兄弟。")
    return None


def _siblings(pair: Pair, path: dict, verses: dict[str, str], lexicon: RoutingLexicon) -> Proof | None:
    a, parent, b = (name for _, name in path["nodes"])
    facts, witnesses, words = list(pair.facts), [], []
    for child, edge in zip((a, b), path["edges"], strict=True):
        if pair.family and (parent != pair.family or pair.left_unit not in edge[4]
                            or edge[3] == kin_terms.ROLE_MOTHER):
            return None
        found = _children_of(parent, child, edge[4], verses, lexicon)
        if not found:
            return None
        if pair.family and found.get(pair.left_unit) != "兒子":
            return None
        pinned = pair.left_unit if child == a else pair.right_unit
        unit = pinned if pinned in found else next(iter(found))
        word = found[unit]
        witnesses.append(unit)
        words.append(word)
        facts.append((f"{child}是{parent}的{word}。", unit))
    term = {"兒子": "兄弟", "女兒": "姊妹"}[words[0]] if words[0] == words[1] else "兄弟姊妹"
    if pair.family:
        term = "同父同母的兄弟"
    return Proof(path, witnesses, facts, f"{pair.prefix}{a}和{b}是{term}。")


def _direct(pair: Pair, path: dict, verses: dict[str, str], lexicon: RoutingLexicon) -> Proof | None:
    """Keep a directly attested title in the direction in which it was written."""
    a, b = pair.left, pair.right
    matches = {}
    for unit in path["edges"][0][4]:
        text = verses.get(unit, "")
        if not text or not all(kin_read.writes(n, text, lexicon) for n in (a, b)):
            continue
        for who, other in ((a, b), (b, a)):
            for m in re.finditer(rf"{other}的(哥哥|弟弟|姊姊|姐姐|妹妹){who}", text):
                matches[who, other, m[1].replace("姐", "姊")] = unit
    if len(matches) != 1:
        return None
    (who, other, term), unit = next(iter(matches.items()))
    if pair.directed and who != a:
        return None
    return Proof(path, [unit], [(f"經文稱{who}為{other}的{term}。", unit)], f"{who}是{other}的{term}。")


def _brothers(a: str, b: str, refs: list[str], verses: dict[str, str],
              lexicon: RoutingLexicon) -> tuple[str, str, str] | None:
    """A's brother B identifies B as male. Independently verify A before using a paternal term."""
    claims = []
    for unit in refs:
        text = verses.get(unit, "")
        if not text or not all(kin_read.writes(n, text, lexicon) for n in (a, b)):
            continue
        for who, other in ((a, b), (b, a)):
            pattern = rf"(?:{other}的?|對{other}說：「[^」]*?你的)(哥哥|弟弟|兄弟){who}"
            for m in re.finditer(pattern, text):
                claims.append((m[1] if who == a else _REVERSE[m[1]], unit, other))
    if not claims or len({word for word, _, _ in claims if word != "兄弟"}) > 1:
        return None
    return next((c for c in claims if c[0] != "兄弟"), claims[0])


def _male(person: kin_people.Person, siblings: tuple[str, str], people: list[kin_people.Person],
          pair: Pair, unit: str, verses: dict[str, str], lexicon: RoutingLexicon) -> list[tuple[str, str]] | None:
    """Verify the second brother using the same family, even when he has namesakes."""
    other = person.label
    if len(people) > 1 and kin_people.held(people, unit) != [person]:
        return None
    if pair.sons and pair.sons.father == other:
        # The visit already identifies him with his wife and both children.
        return []
    for source, text in verses.items():
        if other not in text or not kin_read.writes(other, text, lexicon):
            continue
        if len(people) > 1 and kin_people.held(people, source) != [person]:
            continue
        for parent, group in re.findall(rf"(?:^|[，；。])({NAME})的兒子是([^，。；：]+)", text):
            children = re.split("[、和與]", group)
            if set(siblings) <= set(children):
                return [(f"{siblings[0]}和{siblings[1]}都是{parent}的兒子。", source)]
            if other not in children or not any(_child(other, n, text, lexicon) == "兒子"
                                                for n in (pair.left, pair.right)):
                continue
            facts = [(f"家譜所記的{other}是{parent}的兒子。", source)]
            if len(people) > 1:
                ref = ids.parse(unit)
                title = f"{parent}的兒子{other}"
                links = [u for u, t in verses.items() if u.startswith(f"{ref.book_id}.{ref.chapter}.")
                         and title in t and kin_people.held(people, u) == [person]]
                if len(links) != 1:
                    return None
                facts.append((f"記述這對兄弟的同一章也指明是{title}。", links[0]))
            return facts
    return None


async def _collateral(pair: Pair, path: dict, kinds: tuple[str, ...], verses: dict[str, str],
                      lexicon: RoutingLexicon, second: kin_people.Person | None,
                      reads: neo4j_db.Reads) -> Proof | None:
    names = [n for _, n in path["nodes"]]
    edges = path["edges"]
    index = kinds.index(SIBLING)
    a, b = names[index:index + 2]
    records = await kin_people.candidates([kin_people.end_of_name(n, lexicon) for n in (a, b)], reads)
    brothers = {}
    for pid, label in path["nodes"][index:index + 2]:
        chosen = [p for p in records.get(label, ()) if p.id == pid and not p.conflict]
        if len(chosen) != 1:
            return None
        brothers[label] = chosen[0]
    # Age and sex may only be stated in a second witness. Limit additional
    # reads to four verse slots per edge, fetched together.
    units = [u for edge in edges for u in edge[4][:4]]
    shared = sorted(set(brothers[a].parents) & set(brothers[b].parents))[:2] if pair.sons else []
    units.extend(u for _, _, _, u in shared)
    branch = None
    if pair.sons and second:
        if kinds != (UP, SIBLING, DOWN) or names[1:3] != [pair.sons.father, pair.sons.other_father]:
            return None
        parent_id = path["nodes"][1][0]
        refs = [u for pid, label, role, u in second.parents
                if pid == parent_id and label == names[1] and role != kin_terms.ROLE_MOTHER]
        if len(refs) != 1 or second.id in {pid for pid, _ in path["nodes"]}:
            return None
        units.extend(refs)
        branch = (second.id, second.label, parent_id, refs[0])
    await supplement(verses, units)
    claim = _brothers(a, b, edges[index][4], verses, lexicon)
    if not claim:
        return None
    word, unit, other = claim
    support = _male(brothers[other], (a, b), records[other], pair, unit, verses, lexicon)
    if support is None:
        return None
    brother_facts = [(f"{a}是{b}的{word}。", unit), *support]
    for _, parent, role, source in shared:
        text = verses.get(source, "")
        if role != kin_terms.ROLE_MOTHER and text.startswith(parent + "娶了") and any(
                f"為妻，她給他生了{x}和{y}。" in text for x, y in ((a, b), (b, a))):
            brother_facts.append((f"{a}和{b}都是{parent}的兒子。", source))
            break
    facts, witnesses = list(pair.facts), []
    for a, b, step, edge in zip(names, names[1:], kinds, edges):
        if step == SIBLING:
            facts.extend(brother_facts)
            witnesses.append(brother_facts[0][1])
            continue
        parent, child = (a, b) if step == DOWN else (b, a)
        found = _children_of(parent, child, edge[4], verses, lexicon)
        unit = next((u for u, word in found.items() if word == "兒子"), None)
        if not unit:
            return None
        facts.append((f"{child}是{parent}的兒子。", unit))
        witnesses.append(unit)
    if kinds == (UP, SIBLING, DOWN):
        answer = f"{pair.left}和{pair.right}是堂兄弟。"
        if branch:
            _, child, _, unit = branch
            if _child(names[1], child, verses.get(unit, ""), lexicon) != "兒子":
                return None
            facts.append((f"{child}是{names[1]}的兒子。", unit))
            answer = f"{pair.left}和{child}兩兄弟都是{pair.right}的堂兄弟。"
    else:
        answer = f"{pair.left}是{pair.right}的{_UNCLES[len(edges) - 1][word]}。"
    return Proof(path, witnesses, facts, answer, branch)


async def prove(request: Request, verses: dict[str, str], reads: neo4j_db.Reads,
                lexicon: RoutingLexicon, *, people: dict[str, list[kin_people.Person]] | None = None) -> Proof | None:
    pair = request if isinstance(request, Pair) else request.resolve(verses, lexicon)
    if not pair:
        return None
    if pair.chapter_start:
        intro, family = pair.chapter_start
        await supplement(verses, [intro])
        if not verses.get(intro, "").startswith(family + "的兒子是"):
            return None
    names = (pair.left, pair.right)
    targets = (*names, pair.sons.second) if pair.sons else names
    if people is None:
        people = await kin_people.candidates([kin_people.end_of_name(n, lexicon) for n in targets], reads)
    for name, unit in zip(names, (pair.left_unit, pair.right_unit)):
        if unit:
            people[name] = kin_people.held(people.get(name, ()), unit)
    if pair.sons:
        for child in (pair.left, pair.sons.second):
            people[child] = [p for p in people.get(child, ()) if p.label == child and any(
                label == pair.sons.father for _, label, _, _ in p.parents)]
    matches = []
    if not pair.facts and any(len(people.get(n, ())) > 1 for n in names):
        matches = _family_matches(names, people, verses, lexicon)
        candidates = {(a.person, b.person) for a, b in matches}
        if len(candidates) != 1:
            return None
        x, y = candidates.pop()
    elif any(len(people.get(n, ())) != 1 or people[n][0].conflict for n in targets):
        return None
    else:
        x, y = (people[n][0].id for n in names)
    paths = await reads("kin_path", x=x, y=y)
    if len(paths) != 1:
        return None
    path = paths[0]
    nodes, labels = zip(*path["nodes"])
    if ((nodes[0], nodes[-1]) != (x, y) or (labels[0], labels[-1]) != names
            or len(set(labels)) != len(labels) or len(set(nodes)) != len(nodes)
            or len(path["edges"]) != len(nodes) - 1
            or any({e[0], e[2]} != {a, b} for a, b, e in zip(nodes, nodes[1:], path["edges"]))):
        return None
    steps = kin_terms.steps_of(x, [e[:4] for e in path["edges"]])
    kinds = tuple(s.kind for s in steps)
    if kinds == (UP, UP, DOWN, DOWN) and not pair.facts and not any(s.mother for s in steps):
        return await _cousins(path, people, verses, lexicon, reads)
    if matches:
        # The graph must return the same parents as the text. Do not let a
        # second namesake's verse or a shorter unrelated path prove the pair.
        if kinds != (UP, DOWN):
            return None
        units = next(((a.unit, b.unit) for a, b in matches
                      if (a.parent, b.parent) == (nodes[1], nodes[-2])
                      and a.unit in path["edges"][0][4] and b.unit in path["edges"][-1][4]), None)
        if not units:
            return None
        pair = Pair(*names, *units)
    if kinds == (SIBLING,) and not pair.facts:
        return _direct(pair, path, verses, lexicon)
    if kinds == (UP, DOWN) and not pair.sons:
        return _siblings(pair, path, verses, lexicon)
    if (not pair.family and not any(s.mother for s in steps)
            and kinds in ((SIBLING, DOWN), (SIBLING, DOWN, DOWN), (UP, SIBLING, DOWN))):
        second = people[pair.sons.second][0] if pair.sons else None
        return await _collateral(pair, path, kinds, verses, lexicon, second, reads)
    return None
