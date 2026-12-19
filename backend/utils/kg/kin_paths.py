"""Build small, verse-backed family graphs at read time. No persistent person merges."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import re

from ragcommon import ids
from utils.kg import kin_people, kin_read, kin_semantic
from utils.kg.kin_card import KinCard, verse_ref
from utils.kg.kin_witness import Proof
from utils.kg.kin_series import Edge, series


@dataclass(frozen=True)
class Result:
    kind: str
    card: KinCard
    edges: list[dict]


def _people(text, lexicon):
    hits = kin_people.names_read(text, lexicon)
    return [h for h in hits if kin_people.is_person(text, h, hits)]


def _facts(unit, text, lexicon):
    for clause in re.split("[；。]", text):
        if re.search(r"不是|並非|未曾|豈是|若是|假如|[？?]", clause):
            continue
        people = _people(clause, lexicon)
        if len(people) < 2:
            continue
        first, second = people[:2]
        a, b = first.surface, second.surface
        if clause[:first.start]:
            continue
        link = clause[first.end:second.start]
        tail = clause[second.end:]
        if link == "是" and tail in ("的兒子", "的女兒"):
            yield Edge(b, a, tail[1:], unit)
            continue
        sibling = re.fullmatch("的(兄弟|弟兄|哥哥|弟弟|姊姊|妹妹|妹子)(?:是|名叫)?", link)
        if sibling and not tail:
            yield Edge(a, b, sibling[1], unit)
            continue
        if link in ("娶", "娶了"):
            spouse = second
            if len(people) > 2 and clause[second.end:people[2].start] in ("的女兒", "女兒"):
                spouse = people[2]
            if re.match(r"(?:作|為)妻(?:，|$)", clause[spouse.end:]):
                yield Edge(a, spouse.surface, "妻子", unit)
                if spouse != second:
                    yield Edge(b, spouse.surface, "女兒", unit)
            continue
        family = re.fullmatch(r"的(兒子|女兒)(?:是|有|名叫)?|生了?", link)
        if not family:
            continue
        previous = None
        for child in people[1:]:
            if previous and clause[previous.end:child.start] not in ("、", "和", "與", "及"):
                break
            if clause[child.end:] and clause[child.end] not in "，、和與及":
                break
            yield Edge(a, child.surface, family[1] or "子女", unit)
            previous = child


def _key(unit):
    loc = ids.parse(unit)
    return loc.book_id, loc.chapter, loc.verse


def _records(verses, lexicon):
    last = None
    edges = []
    for unit in sorted(verses, key=_key):
        book, chapter, n = _key(unit)
        if last != (book, chapter, n) and edges:
            yield edges
            edges = []
        facts = list(_facts(unit, verses[unit], lexicon))
        if edges and not facts:
            yield edges
            edges = []
        edges.extend(facts)
        last = book, chapter, (ids.parse(unit).verse_end or n) + 1
    if edges:
        yield edges


def _ancestors(child, parents):
    path = []
    visited = {child}
    while len(path) < 6 and len(parents[child]) == 1:
        edge = parents[child][0]
        if edge.source in visited:
            break
        path.append(edge)
        child = edge.source
        visited.add(child)
        yield child, tuple(path)


_ROLES = {"兒子": "父親", "女兒": "母親"}
_ANCESTORS = {
    ("兒子",): "父親", ("女兒",): "母親",
    ("兒子", "兒子"): "祖父", ("兒子", "女兒"): "祖母",
    ("女兒", "兒子"): "外祖父", ("女兒", "女兒"): "外祖母",
    ("兒子", "兒子", "兒子"): "曾祖父", ("兒子", "兒子", "女兒"): "曾祖母",
    ("兒子", "兒子", "兒子", "兒子"): "高祖父", ("兒子", "兒子", "兒子", "女兒"): "高祖母",
}
_ALIASES = {"爸爸": "父親", "媽媽": "母親", "爺爺": "祖父", "奶奶": "祖母", "外公": "外祖父", "外婆": "外祖母"}


def _lineage(first, last, path, parents, requested=None):
    n = len(path)
    generation = "零一兩三四五六"[n]
    term = "祖先"
    proof = tuple(reversed(path))
    # X 的兒子 identifies the child as male. The parent could be either sex.
    if parents[first]:
        witness = parents[first][0]
        if witness.source in {e.target for e in path}:
            return
        roles = tuple(e.relation for e in (*path[1:], witness))
        if roles in _ANCESTORS:
            term = _ANCESTORS[roles]
            proof = (witness, *proof)
    if requested and requested != term:
        return
    reverse = ""
    if term != "祖先" and path[0].relation in _ROLES:
        if n == 1:
            descendant = path[0].relation
        else:
            prefix = "外" if term.startswith("外") else ("", "", "", "曾", "玄")[n]
            descendant = prefix + (("孫子" if n == 2 else "孫") if path[0].relation == "兒子" else "孫女")
        reverse = f"，{last}是{first}的{descendant}"
    chain = " → ".join([first, *(e.target for e in reversed(path))])
    kind = "generations" if term == "祖先" else "lineage"
    yield kind, f"{first}是{last}的{term}{reverse}，相隔{generation}代。由上往下為{chain}。", proof


_SIBLINGS = {("兒子", "兒子"): "兄弟", ("女兒", "女兒"): "姊妹"}
_NEPHEWS = {("父親", "兒子"): "姪子", ("父親", "女兒"): "姪女",
            ("母親", "兒子"): "外甥", ("母親", "女兒"): "外甥女"}
_UNCLES = {("父親", "兒子"): "伯父或叔父", ("母親", "兒子"): "舅舅",
           ("父親", "女兒"): "姑姑", ("母親", "女兒"): "阿姨"}


def _collateral(a, b, left, right):
    if len(left) < len(right):
        yield from _collateral(b, a, right, left)
        return
    if len(left) == len(right) == 1:
        x, y = left[0].relation, right[0].relation
        if "子女" not in (x, y):
            term = _SIBLINGS.get((x, y), "兄妹或姊弟")
            answer = f"{a}是{left[0].source}的{x}，{b}是{left[0].source}的{y}，所以兩人是{term}。"
            yield "siblings", answer, left + right
    if len(left) == 2 and len(right) == 1:
        role = _ROLES.get(left[1].relation)
        relative = _UNCLES.get((role, right[0].relation))
        if relative and left[0].relation in _ROLES:
            child = _NEPHEWS[role, left[0].relation]
            answer = (f"{a}的{role}是{left[0].source}。{left[0].source}和{b}都是{left[1].source}的子女，"
                      f"所以{b}是{a}的{relative}，{a}是{b}的{child}。")
            yield "uncle_or_aunt", answer, left + right
    if len(left) == len(right) == 2:
        x, y = _ROLES.get(left[-1].relation), _ROLES.get(right[-1].relation)
        if x and y:
            term = "堂親" if x == y == "父親" else "表親"
            answer = (f"{a}的{x}是{left[0].source}，{b}的{y}是{right[0].source}。"
                      f"兩位家長都是{left[-1].source}的子女，所以{a}和{b}是{term}。")
            yield "cousins", answer, left + right


def _parents(edges):
    parents = defaultdict(list)
    for e in edges:
        if e.relation in ("兒子", "女兒", "子女"):
            parents[e.target].append(e)
    return parents


def _nieces(children, relative, parents, edges):
    if any(len(parents[x]) != 1 for x in children):
        return
    facts = tuple(parents[x][0] for x in children)
    parent = facts[0].source
    if parent in (*children, relative) or not all((e.source, e.relation) == (parent, facts[0].relation)
                                                 for e in facts):
        return
    if facts[0].relation == "子女":
        return
    for edge in edges:
        if (edge.source, edge.target) != (relative, parent):
            continue
        if edge.relation in ("兄弟", "弟兄", "哥哥", "弟弟"):
            term = _NEPHEWS["父親", facts[0].relation]
        elif edge.relation in ("妹妹", "姊姊", "妹子"):
            term = _NEPHEWS["母親", facts[0].relation]
        else:
            continue
        subject = "和".join(children) + ("都" if len(children) > 1 else "")
        answer = f"{parent}是{relative}的{edge.relation}，{subject}是{parent}的{facts[0].relation}。"
        yield "nephew_or_niece", answer + f"{subject}是{relative}的{term}。", (edge, *facts)


def _lookup(name, q):
    owner = re.escape(name) + "的"
    titles = "(?P<title>" + "|".join([*_ANCESTORS.values(), *_ALIASES]) + ")"
    target = owner + titles
    question = q.strip(" ，,？?")
    m = re.fullmatch(target + r"(?:是誰|叫[什甚]麼(?:名字)?|是哪一位)", question)
    if not m:
        m = re.fullmatch("誰是" + target, question)
    if m:
        return _ALIASES.get(m["title"], m["title"])


def _resolve(name, requested, edges):
    parents = _parents(edges)
    depth = next(len(seq) for seq, term in _ANCESTORS.items() if term == requested)
    for first, path in _ancestors(name, parents):
        if len(path) == depth and len(parents[first]) == 1:
            yield from _lineage(first, name, path, parents, requested)


def _relations(a, b, edges, anchor):
    parents = _parents(edges)
    if not anchor:
        yield from _nieces([a], b, parents, edges)
        for wife in edges:
            if wife.relation != "妻子" or wife.target != a or len(parents[wife.source]) != 1:
                continue
            son = parents[wife.source][0]
            if son.relation == "兒子" and son.source == b:
                answer = f"{wife.source}是{b}的兒子，{a}是{wife.source}的妻子，所以{a}是{b}的兒媳。"
                yield "daughter_in_law", answer, (son, wife)
    paths = [{p: (), **dict(_ancestors(p, parents))} for p in (a, b)]
    for path in paths:
        furthest = next(reversed(path))
        if any(edge.source in path for edge in parents[furthest]):
            return
    # Only the nearest common ancestor may join the branches.
    for common, left in paths[0].items():
        if common not in paths[1]:
            continue
        right = paths[1][common]
        if len(parents[common]) > 1:
            return
        evidence = ()
        if anchor:
            candidates = dict(_ancestors(anchor, parents))
            if common in candidates:
                evidence = candidates[common]
            elif anchor in paths[0] and anchor in paths[1]:
                evidence = paths[0][anchor]
            else:
                return
        if not left or not right:
            results = _lineage(common, a if left else b, left or right, parents)
        else:
            results = _collateral(a, b, left, right)
        for kind, answer, path in results:
            yield kind, answer, tuple(dict.fromkeys(path + evidence))
        return


# Admit combinations of relationship vocabulary. Unconsumed wording can be an
# event qualifier, another question or a restriction we cannot establish.
_WORDS = re.compile(r"相隔|之間|隔了?|往[上下]|幾代|第幾代|差|數|到|才|中間|人|依序|按順序|列出|寫出|"
                    r"曾祖父|高祖父|祖父|祖先|誰|的|是|和|與|跟|從|請|在|[、，。？！,?\s]|"
                    r"究竟|到底|要|怎麼|應該|哪一位|另一位|這兩|親屬|關係|親戚|有|[甚什]麼|如何|該|稱呼|彼此|兩|按|照|算一代|算|這邊|看|"
                    r"得|這一支|家譜|後人|每傳一次|他們|他|提到|說到|記載|裏|裡|中|堂親|表親|還是|父親|母親|各")


def _complete(q, kind, answer):
    if kind == "generations" and "幾代" not in q:
        return False
    if kind not in ("generations", "lineage") and ("幾代" in q or "祖先" in q):
        return False
    if re.search("堂親|表親", q) and kind != "cousins":
        return False
    if "父親" in q or "母親" in q:
        # A modified endpoint (X 的父親) needs a different path. Only shared
        # requests about the parents of both endpoints are handled here.
        if kind != "cousins" or not re.search(r"他們的(?:父親|母親)各是誰", q):
            return False
    for role in re.findall("曾祖父|高祖父|祖父|父親|母親", q):
        if answer.count("的" + role) < (2 if "各" in q else 1):
            return False
    return True


def _connected(path):
    """Each verse boundary must carry an identity on the proof itself."""
    names = defaultdict(set)
    for edge in path:
        names[edge.unit].update((edge.source, edge.target))
    units = sorted(names, key=_key)
    for before, after in zip(units, units[1:]):
        loc = ids.parse(before)
        if (loc.verse_end or loc.verse) + 1 != ids.parse(after).verse or names[before].isdisjoint(names[after]):
            return False
    return True


# A description identifies a possible endpoint, never a new relationship.
# The model may veto the complete path, but may not supply a missing name.
_EVENT = re.compile(r"(?P<description>[^？?。；]{6,100}?)(?:叫[甚什]麼(?:名字)?|是誰)[？?，,]"
                    r"(?:他|她)?的?(?P<roles>父親(?:和祖父)?|母親|祖父)(?:分別)?(?:是誰|叫[甚什]麼(?:名字)?)[？?]?")


def _matches(description, predicate, lexicon):
    if re.search("沒有|不曾|未曾|不是|並非|若|假如|[？?「」]", predicate):
        return False
    if not all(h.surface in predicate for h in _people(description, lexicon)):
        return False

    def terms(text):
        return {text[i:i+2] for i in range(len(text)-1) if re.fullmatch("[一-鿿]{2}", text[i:i+2])}

    return len(terms(description) & terms(predicate)) >= 3


def _described(event, edges, verses, lexicon):
    parents = _parents(edges)
    for child in list(parents):
        ancestors = list(_ancestors(child, parents))
        depth = 3 if "祖父" in event["roles"] else 2
        if len(ancestors) < depth:
            continue
        path = ancestors[depth-1][1]
        role = _ROLES.get(path[1].relation)
        if not role or role != ("母親" if "母親" in event["roles"] else "父親"):
            continue
        if depth == 3 and path[2].relation != "兒子":
            continue
        predicates = re.split("[；。]", verses[path[0].unit])
        actions = (re.fullmatch(rf"這?{re.escape(child)}(.+)", part) for part in predicates)
        if not any(m and _matches(event["description"], m[1], lexicon) for m in actions):
            continue
        answer = f"這位是{child}。{child}的{role}是{path[0].source}"
        if depth == 3:
            answer += f"，祖父是{path[1].source}"
        yield "path_event", answer + "。", path


def verses_for(sources, books, chapter):
    """Restrict proof documents to their requested scope, dropping headings."""
    verses = {}
    for src in sources:
        for v in kin_read.verses_of(src):
            if chapter and _key(v.unit)[:2] != chapter:
                continue
            if books and {verse_ref(v.unit).split()[0]} != books:
                continue
            # Chapter sources can include a separate heading before the next
            # verse marker. It belongs neither to this verse nor to its quote.
            text = re.sub(r"(?:\n\s*【[^【】\n]+】\s*)+$", "", v.text).rstrip()
            if not text or verses.setdefault(v.unit, text) != text:
                return None
    return verses


async def prove(question, sources, lexicon, *, chapter=None):
    if not re.search("爸爸|媽媽|爺爺|奶奶|外公|外婆|父親|母親|祖父|祖母|幾代|堂親|表親|親屬|關係|稱呼|的誰|的[什甚]麼人", question):
        return None
    books = set(re.findall(r"《([^》]+)》", question))
    q = re.sub(r"《[^》]+》", "", question)
    if chapter:
        q = re.sub(r"第?[零〇一二三四五六七八九十百兩0-9]+章", "", q)
    event = _EVENT.fullmatch(q)
    hits = _people(q, lexicon)
    qualifiers = [h for h in hits if q[h.end:].startswith("這一支")]
    if len(qualifiers) > 1:
        return None
    anchor = qualifiers[0].surface if qualifiers else None
    names = list(dict.fromkeys(h.surface for h in hits if h not in qualifiers))
    requested = _lookup(names[0], q) if len(names) == 1 and not anchor else None
    if not requested and any(q[h.end:].startswith(("的父親", "的母親", "的祖父", "的曾祖父")) for h in hits):
        return None
    for h in reversed(hits):
        q = q[:h.start] + " " + q[h.end:]
    plural = len(names) == 3 and re.search(r"這兩人是\s+的(?:誰|[什甚]麼人)", q) and not anchor
    count = "幾代" in q and not anchor and len(names) == 2 and not event
    ordinary = not _WORDS.sub("", q).strip() and (len(names) == 2 or plural)
    if not (event or requested or count or ordinary):
        return None
    verses = verses_for(sources, books, chapter)
    if not verses:
        return None
    answers = {}
    records = list(_records(verses, lexicon)) if ordinary or event or requested else []
    if requested and sum(names[0] in _parents(record) for record in records) != 1:
        return None
    for edges in records:
        if event:
            options = _described(event, edges, verses, lexicon)
        elif requested:
            options = _resolve(names[0], requested, edges)
        elif plural:
            options = _nieces(names[:2], names[2], _parents(edges), edges)
        else:
            options = _relations(*names, edges, anchor)
        for kind, answer, path in options:
            if _connected(path) and (event or requested or _complete(q, kind, answer)):
                answers[answer] = (kind, path)
    if count and not answers:
        for answer, path in series(q, names, verses, lexicon, question):
            answers[answer] = ("series", path)
    if len(answers) != 1:
        return None
    answer, (kind, path) = answers.popitem()
    units = tuple(sorted({e.unit for e in path}, key=_key))
    proof = Proof(answer, units, kind)
    if event and not await kin_semantic.choose_proof(question, [proof], verses):
        return None
    trace = [{"source": e.source, "target": e.target, "relation": e.relation, "units": [e.unit]}
             for e in path]
    return Result(proof.kind, proof.card(verses), trace)
