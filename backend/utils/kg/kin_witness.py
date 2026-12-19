"""Conservative proof rules. Resolve identities within a cited record, never by global name equality."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import chain
import logging
import re

from ragcommon import ids
from utils.kg import kin_calc, kin_family, kin_people, kin_read
from utils.kg.kin_card import KinCard, verse_ref
from utils.kg.kin_descriptions import RELATION

logger = logging.getLogger(__name__)

_NAME = r"[一-鿿‧]{2,10}"
_RANK = {"長": 1, "次": 2, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
_ORDER = re.compile(rf"(?:(?P<parent>{_NAME})家[裏裡中][，,])?(?P<a>{_NAME})是(?P<b>{_NAME})的"
                    r"(?:哥哥還是弟弟|弟弟還是哥哥)[？?]?")


@dataclass(frozen=True)
class Proof:
    answer: str
    evidence: tuple[str, ...]
    kind: str
    identity: str = ""

    def card(self, verses: dict[str, str]) -> KinCard:
        # One immutable proof block, so that even multi-verse proofs need no ordering call.
        facts = " ".join(f"「{' '.join(verses[k].split())}」【{verse_ref(k)}】" for k in self.evidence)
        return KinCard(text=f"{facts}\n答案：{self.answer}", evidence=self.evidence,
                       lines=2, read_by=kin_calc.CALCULATED)


def _names(text, lexicon):
    hits = kin_people.names_read(text, lexicon)
    return {h.surface for h in hits if kin_people.is_person(text, h, hits)}


def _rank(match, verses, lexicon):
    a, b, family = match["a"], match["b"], match["parent"]
    if a == b:
        return
    for unit, text in verses.items():
        if a not in text or b not in text or _UNCERTAIN.search(text) or not {a, b} <= _names(text, lexicon):
            continue
        for m in re.finditer(rf"({_NAME})的((?:長子|次子)[^；。！？]+)", text):
            owner = [h.surface for h in kin_people.names_read(text, lexicon)
                     if h.end == m.end(1) and h.surface in _names(text, lexicon)]
            if len(owner) != 1 or (family and owner[0] != family):
                continue
            ranks = {}
            for item in m[2].split("，"):
                entry = re.fullmatch(rf"([長次二三四五六七八九])子(?:是|名叫)?({_NAME})", item)
                if not entry or entry[2] in ranks or _RANK[entry[1]] in ranks.values():
                    break
                ranks[entry[2]] = _RANK[entry[1]]
            else:
                if a in ranks and b in ranks:
                    term = "哥哥" if ranks[a] < ranks[b] else "弟弟"
                    yield Proof(f"{a}是{b}的{term}。", (unit,), "rank", owner[0])


_ADDRESS = re.compile(rf"({_NAME})(?:該|應該)(?:怎麼|如何)稱呼({_NAME})[？?]?")
_IN_LAW = re.compile(rf"({_NAME})(?:是|成了)({_NAME})的(?:哪一位姻親|[什甚]麼姻親)[？?]?")
_WIFE = re.compile(rf"從({_NAME})這邊看[，,]({_NAME})是妻子的(?:哥哥還是弟弟|弟弟還是哥哥)[？?]?")


def _affinity(q, verses, lexicon):
    wife = _WIFE.fullmatch(q)
    address = _ADDRESS.fullmatch(q)
    match = wife or address or _IN_LAW.fullmatch(q)
    if not match:
        return
    a, b = match.groups()
    if address:
        a, b = b, a
    if a == b:
        return
    for unit, text in verses.items():
        if not {a, b} <= _names(text, lexicon):
            continue
        if re.search(r"不是|並非|豈是|難道|[？?]", text):
            return
        for m in re.finditer(rf"({a})的妻子?是({b})的(妹子|妹妹|姊姊|姐姐)(?=[，。、；]|$)", text):
            spans = {(h.start, h.end) for h in kin_people.names_read(text, lexicon)}
            if not {m.span(1), m.span(2)} <= spans:
                continue
            younger = m[3].startswith("妹")
            if wife:
                # Both alternatives in this question identify B as male. Do not guess in open questions.
                title = "哥哥" if younger else "弟弟"
                answer = f"按題目的兩個選項，{b}是{a}妻子的{title}。"
            else:
                title = "妹夫" if younger else "姊夫"
                answer = f"{a}是{b}的{title}。"
            yield Proof(answer, (unit,), "marriage")
        if not wife:
            for m in re.finditer(rf"({b})(?:將|把)(?:自己的)?女兒(?:給了?|嫁給)(?:僕人)?({a})為妻", text):
                spans = {(h.start, h.end) for h in kin_people.names_read(text, lexicon)}
                if {m.span(1), m.span(2)} <= spans:
                    yield Proof(f"{a}是{b}的女婿。", (unit,), "marriage")


_MOTHER = re.compile(
    rf"(以色列|猶大)王({_NAME}?)的"
    r"(曾祖母(?:（他祖父的母親）)?|祖母(?:（他父親的母親）)?|(?:祖父|父親)[，,]?他?的母親|母親)"
    r"(?:是誰|叫[什甚]麼(?:名字)?)[？?，,]?"
    r"(?:她?是(?:哪[裏裡]人(?:、誰的女兒)?|誰的女兒)[？?]?)?")
_DEPTH = {"母親": 0, "父親": 1, "祖母": 1, "曾祖": 2, "祖父": 2}


def _son(text, father, child):
    return (bool(re.search(rf"(?:^|王|[，。]){father}的兒子{child}(?=[，。；]|接續|登基|作王|$)", text))
            or (text.startswith(father + "與他列祖") and f"他兒子{child}接續他" in text))


async def _royal(match, view, verses):
    """Verify both the selected succession edges and the referent of 他母親."""
    kingdom, name, relation = match.groups()
    candidates = [x for x in view.chain["J" if kingdom == "猶大" else "I"] if name in view.names(x)]
    if len(candidates) != 1:
        return None
    child = candidates[0]
    depth = _DEPTH[relation[:2]]
    links = []
    for _ in range(depth):
        node = view.nodes[child]
        parent = view.succ(child, -1)
        if (view.edge_type.get((parent, child)) != "son" or not parent
                or node["father"] not in view.names(parent) or not node["prov"].get("father")):
            return None
        links.append((node["prov"]["father"], node["father"], name))
        child, name = parent, node["father"]

    node = view.nodes[child]
    unit = node["prov"].get("mother")
    mother = node["mother"]
    desc = node["mother_desc"] or ""
    if (not unit or not mother or ("女兒" in match[0] and not desc.endswith("的女兒"))
            or ("哪" in match[0] and "人" not in desc)):
        return None
    loc = ids.parse(unit)
    previous = ids.unit_key(loc.book_id, loc.chapter, loc.verse - 1) if loc.verse > 1 else None
    evidence = [key for key, _, _ in links]
    try:
        await kin_family.supplement(verses, [*evidence, unit] + ([previous] if previous else []))
    except Exception:
        logger.warning("Could not verify regnal evidence", exc_info=True)
        return None
    if not all(_son(verses.get(k, ""), f, c) for k, f, c in links):
        return None
    text = verses.get(unit, "")
    fact = f"他母親名叫{mother}" + (f"，是{desc}" if desc else "")
    if not re.search(re.escape(fact) + r"(?=[。，；]|$)", text):
        return None
    if not text.startswith(name + "登基"):
        if (not previous or not text.startswith(("他登基", "他母親"))
                or not re.search(rf"{name}登基[。，]?$", verses.get(previous, ""))):
            return None
        evidence.append(previous)
    evidence.append(unit)
    title = ("母親", "祖母", "曾祖母")[depth]
    answer = f"{match[2]}的{title}是{mother}" + (f"，是{desc}" if desc else "")
    return Proof(answer + "。", tuple(dict.fromkeys(evidence)), "royal")


# Resolve a description only when the question ends in a single kinship request.
_EVENT = re.compile(
    r"(?:《(?P<book>[^》]+)》(?:中|裏|裡)?(?:記載|說|提到)?[，,]?)?"
    r"(?P<clue>[^?？]{5,80}?)"
    r"(?:的?(?:那位|那個人|這位|那人|人)?[，,。]?(?:那位(?P<office>[一-鿿]{1,4})|他|她|此人)?"
    r"(?:叫[什甚]麼(?:名字)?|是誰)[，,？?])?"
    r"[他她]?(?:是|和|跟|與)(?P<kin>[一-鿿‧]{2,8}?)(?:的(?:誰|[什甚]麼(?:人|親屬))|"
    r"(?:有|是)[什甚]麼(?:親屬|親戚)?關係)[?？]?")
_ROLES = r"(兒子|女兒|妻子?|丈夫|哥哥|弟弟|妹妹|姊姊|父親|母親)"
_UNCERTAIN = re.compile(r"不是|並非|沒有|未曾|能否|有沒有|哪|誰|為何|為[什甚]麼|多少|幾個|[？?]")


def _actions(clue, text, *, continuation=False):
    """Require the action to start the predicate, allowing only explicit time and count phrases."""
    def clean(s):
        s = s.replace("著", "着").replace("擊殺", "打死").replace("騎了", "騎着")
        return re.sub(r"[，。；、, ]", "", s)

    clue = re.sub(r"^有一家人", "", clue)
    clue = re.sub(r"(?:的那位|的那個人|的|那位|那個人|的人)?[，。]?$", "", clue)
    clue = clean(clue)
    if len(clue) < 5:
        return False
    count = r"[一二三四五六七八九十百千萬]+"
    start = r"(?:就|便|曾)?"
    if continuation:
        start = rf"(?:現在(?:已經{count}歲)?)?[他她]?(?:有(?:{count}個(?:兒子|孫子)){{1,3}})?並?"
    action = re.escape(clue).replace("打死", rf"打死(?:{count})?")
    return bool(re.match(start + action, clean(text)))


def _roles(text, kin, lexicon):
    hits = kin_people.names_read(text, lexicon)
    people = [h for h in hits if kin_people.is_person(text, h, hits)]
    for rel in people:
        if rel.surface != kin:
            continue
        for actor in people:
            if actor.surface == kin:
                continue
            if actor.start > rel.end:
                m = re.fullmatch(rf"的?{_ROLES}(?:名叫)?", text[rel.end:actor.start])
                if m:
                    yield actor.surface, m[1], text[actor.end:], text[:rel.start]
            elif actor.end < rel.start:
                m = re.match("的" + _ROLES, text[rel.end:])
                if m and re.fullmatch(r"，?是(?:[一-鿿]{1,6}支派)?", text[actor.end:rel.start]):
                    yield actor.surface, m[1], text[rel.end + m.end():], ""


def _next(unit):
    loc = ids.parse(unit)
    return ids.unit_key(loc.book_id, loc.chapter, (loc.verse_end or loc.verse) + 1)


def _continuation(tail, following, actor, clue):
    if not following or _UNCERTAIN.search(following):
        return False
    if re.search(r"看見|命令|吩咐|聽見|叫人|[：「」]", following):
        return False
    if re.match(r"有一?位寡婦", clue):
        if "寡居" not in tail:
            return False
        clue = re.sub(r"^有一?位寡婦", "", clue)
    if following.startswith(("他", "她")) and not tail.endswith("，"):
        if actor not in following or not tail.startswith("作"):
            return False
    elif not tail.endswith("，") or re.match(r"他|她|另|又有", following):
        return False
    return _actions(clue, following, continuation=True)


def _cleft(clue, before):
    # A fronted action identifies the role following 的是. Check any introductory group and office too.
    prefix, _, action = clue.rpartition("，")
    if prefix:
        title = re.fullmatch(r"各[一-鿿]{1,4}(首領|族長|官長)([一-鿿])(?:禮|物)?", prefix)
        if not title or title[1] not in before or title[2] not in action:
            return False
    return bool(re.search(r"的是[^。；，]*$", before) and _actions(action, before.split("的是")[0]))


def _event(match, verses, lexicon):
    kin, clue, book = match["kin"], match["clue"], match["book"]
    if _UNCERTAIN.search(clue) or "》" in clue:
        return
    for unit, text in verses.items():
        if kin not in text or (book and verse_ref(unit).split()[0] != book) or _UNCERTAIN.search(text):
            continue
        for actor, role, tail, before in _roles(text, kin, lexicon):
            if match["office"] and match["office"] not in text:
                continue
            # Restrict the predicate to this subject, stopping at any change of speaker.
            action = re.sub(r"^[，。]?[他她]?(?!的)", "", tail)
            if re.search(r"看見|命令|吩咐|聽見|叫人|[：「」]", action):
                continue
            if _actions(clue, action):
                yield Proof(f"{actor}是{kin}的{role}。", (unit,), "event", unit)
            elif _cleft(clue, before):
                yield Proof(f"{actor}是{kin}的{role}。", (unit,), "event", unit)
            elif _continuation(tail, verses.get(_next(unit)), actor, clue):
                yield Proof(f"{actor}是{kin}的{role}。", (unit, _next(unit)), "event", unit)


_SIBLINGS = re.compile(rf"({_NAME})[和跟與及]({_NAME})" + RELATION +
                       r"(他們的(?:生母|母親)(?:各|分別)是誰[？?]?)?")
_AUNT = re.compile(rf"({_NAME})[和跟與]({_NAME})的生母" + RELATION +
                   r"\2(?:該|應該)(?:怎麼|如何)稱呼\1[？?]?")
_BIRTH = re.compile(rf"他與妻({_NAME})同房，生了([一-鿿‧、]+)。他這些兒子都[^。]*。")
_SONS = re.compile(rf"他的妻({_NAME})給他生的兒子有([一-鿿‧、]+)。")


def _aunt(match, verses, lexicon):
    relative, child = match.groups()
    pattern = rf"({relative})的(妹子|妹妹|姊姊|姐姐)給{_NAME}生了一個(?:兒子|女兒)，名叫({child})(?=[，。；]|$)"
    for unit, text in verses.items():
        if relative == child or not {relative, child} <= _names(text, lexicon):
            continue
        spans = {(h.start, h.end) for h in kin_people.names_read(text, lexicon)}
        for m in re.finditer(pattern, text):
            if {m.span(1), m.span(3)} <= spans:
                term = "姊姊" if m[2].startswith("妹") else "妹妹"
                yield Proof(f"{relative}是{child}生母的{term}，{child}應稱她為姨母。",
                            (unit,), "maternal", unit)


def _births(match, verses, lexicon):
    """A list break (、) and its closing 這些兒子 jointly establish the scope."""
    a, b, ask_mothers = match.groups()
    if a == b:
        return
    for unit, text in verses.items():
        if not text.startswith("他與妻"):
            continue
        evidence = [unit]
        if text.endswith("、") and _next(unit) in verses:
            evidence.append(_next(unit))
            text += verses[evidence[-1]]
        first = _BIRTH.fullmatch(text)
        if not first:
            continue
        entries = [first]
        key = _next(evidence[-1])
        second = _SONS.fullmatch(verses.get(key, ""))
        if second:
            entries.append(second)
        children = [(child, item[1]) for item in entries for child in item[2].split("、")]
        mothers = dict(children)
        if len(mothers) != len(children) or not {a, b} <= mothers.keys():
            continue
        if second and (a in second[2].split("、") or b in second[2].split("、")):
            evidence.append(key)
        people = _names("".join(verses[u] for u in evidence), lexicon)
        if not {a, b, mothers[a], mothers[b]} <= people:
            continue
        term = "同母" if mothers[a] == mothers[b] else "同父異母"
        answer = f"{a}和{b}是{term}兄弟。"
        if ask_mothers:
            answer += f"{a}的生母是{mothers[a]}，{b}的生母是{mothers[b]}。"
        yield Proof(answer, tuple(evidence), "births", unit)


_GRAND = re.compile(rf"({_NAME})的兒子({_NAME})[，,]對({_NAME})來說是"
                    r"(?:爺爺還是外公|外公還是爺爺|祖父還是外祖父|外祖父還是祖父)[？?]?")


def _grand(match, verses, lexicon):
    """Anchor the generation in a local genealogy. Reject a second lineage for the same name."""
    ancestor, grand, child = match.groups()
    if len(set(match.groups())) < 3:
        return
    links = []
    births = []
    for unit, text in verses.items():
        if grand not in text or _UNCERTAIN.search(text):
            continue
        people = _names(text, lexicon)
        if grand not in people:
            continue
        spans = {(h.start, h.end) for h in kin_people.names_read(text, lexicon)}
        for m in re.finditer(rf"({_NAME})的兒子是?({grand})(?=[，。；]|$)", text):
            if {m.span(1), m.span(2)} <= spans:
                links.append((unit, m[1]))
        for m in re.finditer(rf"({grand})將女兒給了(?:僕人)?{_NAME}為妻，給他生了({child})(?=[，。；]|$)", text):
            if {m.span(1), m.span(2)} <= spans and child in people:
                births.append(unit)
    if len(links) != 1 or links[0][1] != ancestor or len(births) != 1:
        return
    start, end = ids.parse(links[0][0]), ids.parse(births[0])
    if (start.book_id, start.chapter) == (end.book_id, end.chapter) and 0 <= end.verse - start.verse <= 4:
        yield Proof(f"{grand}是{child}的外祖父（外公）。", tuple(dict.fromkeys((links[0][0], births[0]))), "maternal")


_SUBJECT = re.compile(rf"({_NAME})是({_NAME})的(?:誰|[什甚]麼人|哪一位親屬)[？?]?")
_LOOKUP = re.compile(rf"({_NAME})的(妻子|丈夫|父親|母親)(?:是誰|叫[什甚]麼(?:名字)?)[？?]?")
_OF_WHOM = re.compile(rf"({_NAME})是誰的{_ROLES}[？?]?")
_PAIR = re.compile(rf"({_NAME})[和跟與及]({_NAME})(?:之間)?[是有][什甚]麼(?:親屬)?關係[？?]?")
_SPOUSE = {"妻子": "丈夫", "丈夫": "妻子"}


@dataclass(frozen=True)
class Relation:
    subject: str
    relative: str
    role: str = ""
    symmetric: bool = False


def _request(q):
    if m := _SUBJECT.fullmatch(q):
        return Relation(m[1], m[2])
    if m := _ADDRESS.fullmatch(q):
        return Relation(m[2], m[1])
    if m := _PAIR.fullmatch(q):
        return Relation(m[1], m[2], symmetric=True)
    if m := _LOOKUP.fullmatch(q):
        return Relation("", m[1], m[2])
    if m := _OF_WHOM.fullmatch(q):
        return Relation(m[1], "", m[2])


def _direct(request, verses, lexicon):
    """Read only explicit predicates between consecutive person spans. Never invert a child's sex."""
    a, b = request.subject, request.relative
    if a == b:
        return
    for unit, text in verses.items():
        if a not in text or b not in text or _UNCERTAIN.search(text) or re.search(r"豈|難道|若|假如|不可|不要", text):
            continue
        hits = kin_people.names_read(text, lexicon)
        people = [h for h in hits if kin_people.is_person(text, h, hits)]
        for left, right in zip(people, people[1:]):
            x, y = left.surface, right.surface
            if x == y or not ({a, b} - {""}) <= {x, y}:
                continue
            link = text[left.end:right.start]
            tail = text[right.end:]
            if re.fullmatch(r"娶了?", link) and tail.startswith(("為妻", "作妻")):
                fact = Relation(y, x, "妻子")
            elif m := re.fullmatch(rf"(?:(?:同|和|與)他?的?|的){_ROLES}(?:是|叫|名叫)?", link):
                if not re.match(r"[，。；、：]|$|說|作|來|去|死|生", tail):
                    continue
                fact = Relation(y, x, m[1])
            elif link == "是" and (m := re.match(rf"的{_ROLES}(?=[，。；]|$)", tail)):
                fact = Relation(x, y, m[1])
            else:
                continue
            role = "妻子" if fact.role == "妻" else fact.role
            f, g = fact.subject, fact.relative
            if not request.symmetric and ((a and a != f) or (b and b != g)):
                if role not in _SPOUSE:
                    continue
                role, f, g = _SPOUSE[role], g, f
            if request.role and request.role != role:
                continue
            yield Proof(f"{f}是{g}的{role}。", (unit,), "role", unit)


_LOSS = re.compile(r"([一-鿿‧]{4,22}?)(?:的時候|時)[，,]([一-鿿]{2,10}?)(?:的時候|時)"
                   rf"(?:失去|喪失|喪了)的(?:那個)?人[，,]是({_NAME})的(?:甚麼|什麼)(?:親屬|人)[？?]?")
_TWO_SONS = re.compile(rf"；([一-鿿]{{2,10}})的時候，喪了(長|幼)子({_NAME})"
                       rf"；([一-鿿]{{2,10}})的時候，喪了(長|幼)子({_NAME})(?=[，。；]|$)")


def _loss(match, verses, lexicon):
    event, stage, other = match.groups()
    for unit, text in verses.items():
        if other not in text or _UNCERTAIN.search(text):
            continue
        spans = {(h.start, h.end) for h in kin_people.names_read(text, lexicon)}
        for m in _TWO_SONS.finditer(text):
            if not {m.span(3), m.span(6)} <= spans or len({m[3], m[6]}) != 2:
                continue
            context = text[:m.start()].split("，")[-1]
            if not re.search(re.escape(event) + r"(?:城|殿)?$", context):
                continue
            if not any(h.start == context.rfind(event)
                       for h in kin_people.names_read(context, lexicon)):
                continue
            if m[2] == m[5] or m[1] == m[4]:
                continue
            for offset, sibling in ((0, m[6]), (3, m[3])):
                if m[1 + offset] == stage and other == sibling:
                    term = "哥哥" if m[2 + offset] == "長" else "弟弟"
                    yield Proof(f"{m[3 + offset]}是{other}的{term}。", (unit,), "event_rank", unit)


async def prove(question: str, sources: list[dict], active, *, allow_regnal: bool) -> tuple[str, KinCard] | None:
    """Require a unique, fully cited answer across all interpretations of this question."""
    q = question.strip()
    book = re.match(r"《([^》]+)》[中裡裏]?[，,]?", q)
    bare = q[book.end():] if book else q
    royal = _MOTHER.fullmatch(q) if not book and allow_regnal and active.regnal else None
    request = _request(bare)
    rules = ((_ORDER, _rank), (_GRAND, _grand), (_AUNT, _aunt), (_SIBLINGS, _births),
             (_LOSS, _loss), (_EVENT, _event))
    matched = [(fn, m) for pattern, fn in rules if (m := pattern.fullmatch(q if fn == _event else bare))]
    affinity = _ADDRESS.fullmatch(bare) or _WIFE.fullmatch(bare) or _IN_LAW.fullmatch(bare)
    if not (matched or request or royal or affinity):
        return None
    verses = {}
    for source in sources:
        for v in kin_read.verses_of(source):
            if book and verse_ref(v.unit).split()[0] != book[1]:
                continue
            if verses.setdefault(v.unit, v.text) != v.text:
                return None
    if not verses:
        return None
    if royal:
        proof = await _royal(royal, active.regnal.view, verses)
        return (proof.kind, proof.card(verses)) if proof else None
    if affinity:
        matched.append((_affinity, bare))
    if request:
        matched.append((_direct, request))
    proofs = chain.from_iterable(fn(m, verses, active.lexicon) for fn, m in matched)
    found = {}
    for proof in proofs:
        found.setdefault((proof.answer, proof.identity), proof)
    if len(found) != 1:
        return None
    proof = next(iter(found.values()))
    return proof.kind, proof.card(verses)
