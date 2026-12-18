"""Answer narrowly identified kinship questions with a cited, directed proof.

Only R3 evidence mode calls this module. A failed proof leaves the ordinary card
and reading step available. Graph role P does not establish a person's sex.
"""

import logging
import re
import time
from dataclasses import dataclass, replace

from database import neo4j_db
from ragcommon import ids
from ragcommon.routing import RoutingLexicon
from serving import graph
from utils.kg import kin_card, kin_descriptions, kin_family, kin_people, kin_read, kin_terms
from utils.kg.kin_card import KinCard, verse_ref

logger = logging.getLogger(__name__)
CALCULATED = "calculated"
_ASK = r"(?:[什甚]麼人|誰|哪一位親屬)[？?]?"
_BETWEEN = r"[，,]?中間(?:依序)?(?:隔了|有)?(?:哪)?幾代人[？?]?"


@dataclass(frozen=True)
class Lineal:
    target: kin_people.End
    child: kin_people.End
    side: str | None
    parent: str
    child_word: str | None


@dataclass(frozen=True)
class Between:
    start: kin_people.End
    end: kin_people.End
    wife_brother: bool = False
    king: bool = False


@dataclass(frozen=True)
class FathersRelative:
    father: str
    relative: str
    child: kin_people.End
    titles: tuple[str, ...] = ()
    word: str = ""


_UNCLE = {"伯父": "伯祖父", "伯伯": "伯祖父", "叔叔": "叔祖父", "叔父": "叔祖父"}


Request = Lineal | Between | FathersRelative | kin_descriptions.Request


def parse_question(text: str, lexicon: RoutingLexicon) -> Request | None:
    """Match the whole question against names at their actual word boundaries."""
    ends = kin_people.read_question(text, lexicon).ends
    if pair := kin_descriptions.parse(text, ends):
        return pair
    if len(ends) not in (2, 3):
        return None
    target, child = ends[0], ends[-1]
    a, b = re.escape(target.surface), re.escape(child.surface)
    if len(ends) == 3:
        who = re.escape(ends[1].surface)
        tail = rf"{who}[，,]?(?:論親屬關係[，,]?)?是{b}的" + _ASK
        match = re.fullmatch(rf"在{a}朝中作([一-鿿]{{1,6}}?)(?:、又作([一-鿿]{{1,6}}?))?的(?:那位)?" + tail, text)
        if match:
            return FathersRelative(target.surface, ends[1].surface, child, tuple(filter(None, match.groups())))
        match = re.fullmatch(a + "的(" + "|".join(_UNCLE) + ")" + tail, text)
        if match:
            return FathersRelative(target.surface, ends[1].surface, child, word=match[1])
    if len(ends) == 2:
        if re.fullmatch(rf"從{a}(?:往下)?到{b}" + _BETWEEN, text):
            return Between(target, child)
        match = re.fullmatch(rf"{a}的?妻子的兄弟[和與]{b}(王)?有血緣關係嗎[？?](?:如果有，)?從他往下到{b}"
                             + _BETWEEN, text)
        if match:
            return Between(target, child, True, bool(match[1]))
    parent = ends[1].surface if len(ends) == 3 else ""
    qualifier = re.escape(parent) + "的(兒子|女兒)" if parent else ""
    match = re.fullmatch(r"(?:從?(母|父)(?:親那一邊|方|系)(?:算|來算)?[，,]?)?"
                         + a + "是" + qualifier + b + "的" + _ASK, text)
    if match:
        return Lineal(target, child, match[1], parent, match[2] if parent else None)
    return None


async def _collateral(request: FathersRelative, verses: dict[str, str], reads: neo4j_db.Reads,
                      lexicon: RoutingLexicon) -> KinCard | None:
    """The cited office identifies the relative locally. Never join it to a namesake's graph ID."""
    father, who, child = request.father, request.relative, request.child.surface
    matches = []
    for unit, text in verses.items():
        for word in _UNCLE:
            phrase = f"{father}的{word}{who}"
            if phrase not in text or (request.word and word != request.word):
                continue
            if not all(kin_read.writes(n, text, lexicon) for n in (father, who)):
                continue
            clause = text.partition(phrase)[2].partition("。")[0]
            if request.titles and (not clause.startswith("作" + request.titles[0])
                                   or not all("作" + title in clause for title in request.titles)):
                continue
            matches.append((unit, word))
    if len(matches) != 1:
        return None
    unit, word = matches[0]
    people = (await kin_people.candidates([request.child], reads)).get(child, ())
    if len(people) != 1 or people[0].conflict:
        return None
    rows = await reads("kin_up", x=people[0].id, depth=1)
    paths = [p for p in rows if len(p["edges"]) == 1 and p["nodes"][-1][1] == father]
    if len(paths) != 1:
        return None
    path = paths[0]
    edge = path["edges"][0]
    if edge[:3] != [path["nodes"][-1][0], kin_terms.PARENT_OF, people[0].id] or edge[3] == kin_terms.ROLE_MOTHER:
        return None
    family = re.escape(child) + "是" + re.escape(father) + r"的妻[一-鿿‧]{1,12}生的"
    evidence = next((u for u in edge[4] if u in verses and (
        re.search(family, verses[u]) or f"{child}的父親是{father}" in verses[u]
        or f"{father}是{child}的父親" in verses[u])), None)
    if not evidence:
        return None
    office = f"（{'、'.join(request.titles)}）" if request.titles else ""
    facts = [(f"{child}的父親是{father}。", evidence), (f"{who}{office}是{father}的{word}。", unit)]
    return _proof(path, [evidence], facts, f"父親的{word}稱為{_UNCLE[word]}，{who}是{child}的{_UNCLE[word]}。")


async def _between(request: Between, verses: dict[str, str], reads: neo4j_db.Reads,
                   lexicon: RoutingLexicon) -> KinCard | None:
    start, end = request.start, request.end
    facts = []
    family = None
    if request.wife_brother:
        # The wife's father ties the description to the named genealogy. Do
        # not pick the graph record of a namesake on path length alone.
        matches = []
        for unit, text in verses.items():
            m = re.search(re.escape(start.surface) + r"娶了(\w+?)的女兒，(\w+?)的(?:妹妹|姊姊)，(\w+?)為妻", text)
            if m and all(kin_read.writes(n, text, lexicon) for n in (start.surface, *m.groups())):
                matches.append((unit, *m.groups()))
        if len(matches) != 1:
            return None
        unit, family, brother, wife = matches[0]
        facts.append((f"{start.surface}的妻子是{wife}，她的兄弟是{brother}。", unit))
        start = kin_people.end_of_name(brother, lexicon)
    people = await kin_people.candidates([start, end], reads)
    left = [p for p in people.get(start.surface, ()) if not family or any(
        label == family for _, label, _, _ in p.parents)]
    right = [p for p in people.get(end.surface, ()) if not request.king or any(
        end.surface + "王" in verses.get(u, "") for u in p.units)]
    if len(left) != 1 or len(right) != 1 or left[0].conflict or right[0].conflict:
        return None
    paths = await reads("kin_path", x=left[0].id, y=right[0].id)
    if len(paths) != 1:
        return None
    path = paths[0]
    names = [n for _, n in path["nodes"]]
    steps = kin_terms.steps_of(left[0].id, [e[:4] for e in path["edges"]])
    if (not steps or any(s.kind != kin_terms.DOWN for s in steps) or len(set(names)) != len(names)
            or names[0] != start.surface or names[-1] != end.surface):
        return None
    witnesses = []
    for older, younger, edge in zip(names, names[1:], path["edges"]):
        pattern = re.escape(older) + r"(?:從[一-鿿‧]{1,12})?生" + re.escape(younger) + r"(?=王|[；。，]|$)"
        unit = next((u for u in edge[4] if u in verses and re.search(pattern, verses[u])
                     and all(kin_read.writes(n, verses[u], lexicon) for n in (older, younger))), None)
        if not unit:
            return None
        if family and older == start.surface and f"{family}生{older}" not in verses[unit]:
            return None
        witnesses.append(unit)
        facts.append((f"{older}生{younger}。", unit))
    middle = names[1:-1]
    between = f"中間共 {len(middle)} 人，依序是{'、'.join(middle)}。" if middle else "中間沒有其他人。"
    return _proof(path, witnesses, facts, f"{names[0]}與{names[-1]}有直系血緣關係，相差 {len(steps)} 代。{between}")


async def _evidence(path: dict, verses: dict[str, str], extra: list[str]) -> list[str]:
    """Use a retrieved verse for each edge, fetching only missing witnesses in one batch."""
    units = [next((u for u in edge[4] if u in verses), edge[4][0]) for edge in path["edges"]]
    await kin_family.supplement(verses, [*units, *extra])
    return units


def _proof(path: dict, witnesses: list[str], facts: list[tuple[str, str]], conclusion: str,
           branch: tuple[str, str, str, str] | None = None) -> KinCard:
    nodes, names = zip(*path["nodes"])
    evidence = tuple(dict.fromkeys(unit for _, unit in facts))
    lines = [f"{text}【{verse_ref(unit)}】" for text, unit in facts]
    lines.append("答案：" + conclusion)
    edges = tuple((a, kind, b, unit)
                  for (a, kind, b, _, _), unit in zip(path["edges"], witnesses, strict=True))
    seeds, persons = (names[0], names[-1]), (nodes[0], nodes[-1])
    if branch:
        child, name, parent, unit = branch
        nodes, names = (*nodes, child), (*names, name)
        seeds, persons = (seeds[0], name, seeds[1]), (persons[0], child, persons[1])
        edges += ((parent, kin_terms.PARENT_OF, child, unit),)
    return KinCard(text="\n".join(lines), seeds=seeds, persons=persons,
                   nodes=nodes, names=names, edges=edges, hops=len(witnesses), lines=len(lines),
                   evidence=evidence, read_by=CALCULATED)


async def _lineal(request: Lineal, verses: dict[str, str], reads: neo4j_db.Reads,
                 lexicon: RoutingLexicon) -> KinCard | None:
    target, child, parent, side = request.target, request.child, request.parent, request.side
    people = await kin_people.candidates([target, child], reads)
    children = [p for p in people.get(child.surface, ()) if not parent or any(
        label == parent for _, label, _, _ in p.parents)]
    # Two namesakes can even have parents of the same name. Check both
    # bounded walks when the question specified both a parent and a side.
    if (not children or len(children) > 2 or any(p.conflict for p in children)
            or (len(children) > 1 and not (parent and side))):
        return None
    targets = {p.id for p in people.get(target.surface, ()) if not p.conflict}
    if not targets or (len(targets) > 1 and not (parent and side)):
        return None
    paths = []
    for person in children:
        rows = await reads("kin_up", x=person.id, depth=3)
        if len(rows) >= 64:
            return None
        paths.extend((person, p) for p in rows if p["nodes"][-1][0] in targets)
    if not paths and not side and not parent:
        # A plain "X 是 Y 的誰" may ask about a collateral relative.
        pair = kin_descriptions.Pair(target.surface, child.surface, directed=True)
        proof = await kin_family.prove(pair, verses, reads, lexicon, people=people)
        return _proof(*proof) if proof else None
    if len(paths) != 1:
        return None
    person, path = paths[0]
    names = [n for _, n in path["nodes"]]
    steps = kin_terms.steps_of(person.id, [e[:4] for e in path["edges"]])
    if (len(steps) not in (2, 3) or any(s.kind != kin_terms.UP for s in steps)
            or len(set(names)) != len(names) or names[0] != child.surface or names[-1] != target.surface):
        return None
    family_units = [unit for _, label, _, unit in person.parents if label == parent]
    if parent and len(family_units) != 1:
        return None
    units = await _evidence(path, verses, family_units)
    facts = []
    if parent:
        unit = family_units[0]
        text = verses.get(unit, "")
        word = request.child_word
        if not any(link in text for link in (f"{parent}的{word}{names[0]}",
                                             f"{parent}之妻{names[1]}的{word}是{names[0]}")):
            return None
        facts.append((f"{names[0]}是{parent}的{word}。", unit))
    roles = [{"母"} if step.mother else set() for step in steps]
    for index, (younger, older, unit) in enumerate(zip(names, names[1:], units)):
        text = verses.get(unit, "")
        if not all(kin_read.writes(n, text, lexicon) for n in (younger, older)):
            return None
        explicit = {s for s in ("父", "母") if f"{younger}的{s}親是{older}" in text
                    or f"{older}是{younger}的{s}親" in text}
        roles[index].update(explicit)
        words = [w for w in ("兒子", "女兒") if f"{older}的{w}{younger}" in text]
        if len(words) > 1:
            return None
        if index and words:
            # X is Y's daughter establishes X's sex, not Y's.
            roles[index - 1].add("母" if words[0] == "女兒" else "父")
        if explicit:
            fact = f"{younger}的{next(iter(explicit))}親是{older}。"
        elif words:
            fact = f"{younger}是{older}的{words[0]}。"
        elif f"{older}所生的是{younger}" in text or f"{older}生{younger}" in text:
            fact = f"{older}生{younger}。"
        else:
            return None
        facts.append((fact, unit))
    # Use an explicit title in the same chapter, with the same next generation.
    last = ids.parse(units[-1])
    titles = {}
    for unit, text in verses.items():
        ref = ids.parse(unit)
        if (ref.book_id, ref.chapter) != (last.book_id, last.chapter) or names[-2] not in text:
            continue
        # 家 ordinarily marks a household. In a destination such as 到你外祖某某家裏
        # the title names its owner. Keep the ordinary name boundaries elsewhere.
        location = re.sub(r"家[裏裡]", " ", text)
        for title, sex in (("外祖", "父"), ("祖父", "父"), ("祖母", "母"), ("父親", "父"), ("母親", "母")):
            if title + names[-1] in text and all(kin_read.writes(n, location, lexicon) for n in names[-2:]):
                titles[sex] = (f"提到{names[-2]}的經文也稱{names[-1]}為「{title}」。", unit)
    if titles and not roles[-1]:
        facts.append(next(iter(titles.values())))
    roles[-1].update(titles)
    if any(len(r) != 1 for r in roles) or (side and side not in roles[0]):
        return None
    verified = [next(iter(r)) for r in roles]
    term = kin_terms.verified_ancestor(verified)
    if not term:
        return None
    chain = " → ".join(names)
    return _proof(path, units, facts, f"從{verified[0]}親這邊往上共 {len(steps)} 代（{chain}），"
                                      f"{names[-1]}是{names[0]}的{term}。")


async def calculate(question: str, results: list[dict], stats: dict, active) -> KinCard | None:
    """Return a card, an auditable abstention, or None if this calculation was not requested."""
    if active.kg is None or "kin_card" not in stats.get("graph_strategies", ()):
        return None
    if any((stats.get(k) or {}).get("skip_reason") in (neo4j_db.TIMEOUT, neo4j_db.UNAVAILABLE, "error")
           for k in ("kin_card", "graph_walk", "person_pair")):
        return None
    reads = neo4j_db.Reads(active.build.build_id)
    started = time.perf_counter()
    try:
        request = parse_question(question, active.lexicon)
        if request is None or not (await graph.usable()).ready:
            return None
        verses = {v.unit: v.text for result in results for v in kin_read.verses_of(result)}
        if isinstance(request, kin_descriptions.ListQuestion):
            result = request.verify(verses, active.lexicon)
            card = None
            if result:
                unit, fact, answer = result
                card = KinCard(text=f"{fact}【{verse_ref(unit)}】\n答案：{answer}", evidence=(unit,),
                               lines=2, read_by=CALCULATED)
        elif isinstance(request, Between):
            card = await _between(request, verses, reads, active.lexicon)
        elif isinstance(request, FathersRelative):
            card = await _collateral(request, verses, reads, active.lexicon)
        elif isinstance(request, Lineal):
            card = await _lineal(request, verses, reads, active.lexicon)
        else:
            proof = await kin_family.prove(request, verses, reads, active.lexicon)
            card = _proof(*proof) if proof else None
        card = card or kin_card.skipped("unverified")
    except neo4j_db.Skipped as exc:
        card = kin_card.skipped(exc.reason)
    except Exception as exc:
        logger.warning("Kinship calculation skipped: %r", exc)
        card = kin_card.skipped("error")
    return replace(card, n_cypher=reads.n, ms=round((time.perf_counter() - started) * 1000, 2))
