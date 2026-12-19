"""Bind the participants of an unresolved question to verse-local evidence."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import re

from ragcommon import ids
from utils.question_refs import read_question
from utils import answer_parts as parts
from utils.kg import kin_paths
from utils.kg.kin_card import verse_ref


@dataclass(frozen=True)
class Binding:
    subject: str
    target: str
    kinds: tuple[str, ...]
    side: str = ""
    requests: tuple[str, ...] = ()
    event: str = ""


def _bind(question, names):
    if m := _PAIR.fullmatch(question):
        return Binding(m[1], m[2], ("unnamed",))
    if m := _DIALOGUE.fullmatch(question):
        return Binding(m["actor"], "請教對象", ("identity", "relation", "reply"), event=m["event"] or "")
    if parallel := _parallel(question, names):
        return parallel
    if relation := _relationship_query(question, names):
        return relation
    requests = list(parts._plan(question))
    kinds = tuple(p.kind for p in requests)
    if len(requests) == 1 and len(names) == 2:
        text = requests[0].text
        age = _AGE_QUERY.search(text)
        if age and re.fullmatch(
            rf"(?:[在按照據]?《[^》]+》(?:中|裏|裡)?[，,]?)?{names[0]}[和與跟、]{names[1]}"
            r"(?:兩(?:兄弟|姊妹|人))?[，,]?", text[:age.start()]
        ):
            return Binding(*names, ("age",))
    if kinds in (("distance",), ("distance", "intermediate")):
        # The relative clause identifies the subject. Its own object is not
        # one of the two ends of the pedigree.
        if not 2 <= len(names) <= 8:
            return
        first = requests[0].text
        if re.search("並非|不是|不曾|若是|哪|多久|何時|為何|誰|多少|什麼|甚麼", first):
            return
        mentions = [name for name in names if name in first]
        if len(mentions) < 2:
            return
        child, parent = mentions[-2:]
        if not re.search(rf"的{child}[，,]往上(?:數|追)?幾代(?:才)?到{parent}$", first):
            return
        if len(requests) > 1 and not re.fullmatch(
            rf"(?:請)?(?:從{child}的父親(?:開始|起)[，,])?(?:依次|依序|按順序)?"
            r"(?:說出|列出)?中間(?:依次|依序)?(?:的人|是誰|有哪些人|有哪些名字)", requests[1].text
        ):
            return
        return Binding(child, parent, kinds, requests=tuple(p.text for p in requests))


def _prove(binding, question, verses, supporting, draft, lexicon):
    if binding.kinds[0] in ("father", "mother"):
        return _lookup(binding, verses, draft, lexicon)
    if binding.kinds == ("unnamed",):
        return _unnamed(binding, question, verses, draft)
    if binding.kinds == ("identity", "relation", "reply"):
        return _dialogue(binding, verses, draft, lexicon)
    if binding.kinds == ("age",):
        return _age(binding, verses, draft)
    if binding.kinds[0] == "affinity":
        return _title(binding, verses, supporting, draft, lexicon)
    if binding.kinds[0] == "distance":
        return parts._generations(binding.requests, (binding.subject, binding.target), verses, draft, lexicon)


def check(question, draft, sources, lexicon):
    trace = dict(status="unbound", draft_sha=hashlib.sha256(draft.encode()).hexdigest(),
                 subject="", target="", background=[], parts=[])
    clean = re.sub(r"《[^》]+》", "", question)
    names = list(dict.fromkeys(h.surface for h in kin_paths._people(clean, lexicon)))
    binding = _bind(question, names)
    if not binding:
        return draft, trace
    trace.update(subject=binding.subject, target=binding.target, event=binding.event, side=binding.side,
                 background=[n for n in names if n not in (binding.subject, binding.target)])
    available = kin_paths.verses_for(sources, set(), None) or {}
    verses = parts._scope(question, available)
    supporting = verses if re.search("只|僅|單|限|不得|不可", question) else available
    claims = re.sub(r"「[^「」\n]+」|【[^【】\n]+】", "", draft).replace("**", "")
    proofs = _prove(binding, question, verses, supporting, claims, lexicon) if verses else None
    if not proofs or tuple(p.kind for p in proofs) != binding.kinds:
        proofs = [parts.Part(k, binding.subject, "unresolved", "", ()) for k in binding.kinds]
    trace["parts"] = [asdict(p) for p in proofs]
    if any(p.state == "unresolved" or not p.units for p in proofs):
        trace["status"] = "unresolved"
        return draft, trace
    if all(p.state == "matched" for p in proofs):
        trace["status"] = "kept"
        return draft, trace
    trace["status"] = "corrected"
    return "\n".join(p.conclusion + "。" + "".join(f"【{verse_ref(u)}】" for u in p.units)
                     for p in proofs), trace


_NAME = r"[一-鿿‧]{2,10}"
_WIFE = re.compile(rf"娶了?({_NAME})的女兒，({_NAME})的(?:妹妹|姊姊|妹子)，({_NAME})為妻，"
                   r"她給他生了([一-鿿‧、]+)[。；]")


def _relatives(child, target, verses, supporting, lexicon):
    for unit, text in verses.items():
        if parts._NEGATIVE.search(text):
            continue
        for h in kin_paths._people(text, lexicon):
            parent = h.surface
            if parent in (child, target) or not re.match(rf"的(?:兒子|女兒){child}", text[h.end:]):
                continue
            if not re.search(rf"(?:{parent}的(?:妹妹|妹子|姊姊){target}|"
                             rf"{target}是(?:[^，。；]+，)?{parent}的(?:妹妹|妹子|姊姊)[，。；])", text):
                continue
            loc = ids.parse(unit)
            prev = f"{loc.book_id}.{loc.chapter}.{loc.verse-1}"
            if re.match(rf"{parent}的母親(?:{_NAME})?見她兒子死了[，。]", verses.get(prev, "")):
                yield "父親", parent, "姑姑", (prev, unit)
            elif f"{child}的父親是{parent}" in text:
                yield "父親", parent, "姑姑", (unit,)
        for m in _WIFE.finditer(text):
            father, sibling, mother, children = m.groups()
            if sibling != target or child not in children.split("、"):
                continue
            if len({father, sibling, mother, child}) != 4:
                continue
            # "X's sister" gives no sex for X. Require the same named
            # parent's son/daughter statement, even for a familiar name.
            for key, line in supporting.items():
                if parts._NEGATIVE.search(line):
                    continue
                for role in ("兒子", "女兒"):
                    if re.search(rf"{father}的{role}{sibling}(?:[，。；、]|$)", line):
                        yield "母親", mother, kin_paths._UNCLES["母親", role], (unit, key)


def _title(binding, verses, supporting, draft, lexicon):
    child, target = binding.subject, binding.target
    paths = {}
    for candidates in (_relatives(child, target, verses, supporting, lexicon),
                       _family_paths(child, target, verses, lexicon)):
        for side, via, title, units in candidates:
            if not binding.side or side == binding.side:
                paths[side, via, title] = units
    if len(paths) != 1:
        return
    (side, via, title), units = next(iter(paths.items()))
    if any(parts._NEGATIVE.search(line) and sum(n in line for n in (child, via, target)) >= 2
           for line in verses.values()):
        return
    claim = f"{target}是{child}的{title}"
    state = "matched" if claim in draft else "missing"
    result = [parts.Part("affinity", child, state, claim, units)]
    if "intermediate" in binding.kinds:
        result.append(parts.Part("intermediate", child, "matched" if via in draft else "missing",
                                 f"中間一代是{child}的{side}{via}", units))
    return result


_AGE_QUERY = re.compile(r"(?:誰|哪一位|哪一個|哪個)(?:的)?"
                        r"(?:(?:年紀|年齡)(?:比較|較|更)?[大小]|(?:比較|較|更)?(?:年長|年幼|年輕|年紀大|年紀小))$")
_RANK = r"(哥哥|姊姊|姐姐|弟弟|妹妹|妹子)"


def _after(unit):
    loc = ids.parse(unit)
    return f"{loc.book_id}.{loc.chapter}.{(loc.verse_end or loc.verse)+1}"


def _relative_order(a, b, verses):
    # In "A 的哥哥 B", B is older. Do not transfer a short form
    # between passages. It must follow the full relationship directly.
    for unit, text in verses.items():
        if a not in text or b not in text:
            continue
        if parts._NEGATIVE.search(text):
            yield None, ()
            continue
        for m in re.finditer(rf"{a}的{_RANK}(?:是|名叫)?{b}|{b}是{a}的{_RANK}", text):
            yield m[1] or m[2], (unit,)
        if not re.search(rf"{b}的(?:兄弟|弟兄|姊妹){a}。$", text):
            continue
        following = _after(unit)
        short = re.split("[‧·]", b)[0]
        found = re.match(rf"[他她](?:就|先|又)?(?:找[著着到]|去找|遇見|看見|看[著着])"
                         rf"自己的{_RANK}{short}(?=[，。；])", verses.get(following, ""))
        if found:
            yield found[1], (unit, following)


def _age(binding, verses, draft):
    x, y = binding.subject, binding.target
    orders = {}
    for a, b in ((x, y), (y, x)):
        for rank, units in _relative_order(a, b, verses):
            if not rank:
                return
            pair = (b, a) if rank in ("哥哥", "姊姊", "姐姐") else (a, b)
            orders[pair] = units
    if len(orders) != 1:
        return
    (older, younger), units = next(iter(orders.items()))
    claim = f"{older}比{younger}年長"
    state = "matched" if claim in draft else "missing"
    if f"{younger}比{older}年長" in draft:
        state = "conflict"
    return [parts.Part("age", x, state, f"{claim}，{younger}比{older}年輕", units)]


# "Who did she consult?" and "How are they related?" ask for
# different facts, even when the speaker is introduced only by a role.
_DIALOGUE = re.compile(
    r"(?:(?P<event>[一-鿿‧]{2,10}?(?:的)?(?:生日宴|宴席|筵席))上[，,])?(?P<actor>(?P<act>跳舞|唱歌|彈琴|服事)的(?:女孩|女子|少女))"
    r"(?:出去|去)?向誰(?:請教|詢問)(?:該求[甚什]麼)?[？?]"
    r"(?:那人|此人|對方)(?:跟|和|與)她是[什甚]麼關係[，,？?]"
    r"(?:又)?(?:給了她[什甚]麼(?:主意|建議)|怎麼回答她|說了[什甚]麼)[？?]?")


def _dialogue(binding, verses, draft, lexicon):
    outcomes = {}
    actors = set()
    action = binding.subject.split("的")[0]
    for unit, line in verses.items():
        context = ()
        if binding.event:
            host = re.sub(r"的?(?:生日宴|宴席|筵席)$", "", binding.event)
            loc = ids.parse(unit)
            key = f"{loc.book_id}.{loc.chapter}.{loc.verse-1}"
            scene = verses.get(key, "")
            if not re.search(rf"{host}(?:王)?(?:就)?(?:擺設|設)(?:筵席|宴席|宴)", scene):
                continue
            if "生日宴" in binding.event and not re.search(rf"{host}的?生日", scene):
                continue
            context = (key,)
        if action not in line or re.search("並非|沒有|不是|假如", line):
            continue
        for h in kin_paths._people(line, lexicon):
            if not re.match(rf"的女兒(?:進來|來|在眾人面前)?{action}(?=[。，；])", line[h.end:]):
                continue
            parent = h.surface
            actors.add(parent)
            # An unnamed "daughter of X" does not by itself show
            # that X is the mother being consulted.
            witnesses = [u for u, t in verses.items()
                         if kin_paths._key(u)[:2] == kin_paths._key(unit)[:2]
                         and not parts._NEGATIVE.search(t)
                         and re.search(rf"(?:妻子|妻|女兒){parent}(?=[。，；的])", t)]
            if not witnesses:
                continue
            reply_unit = _after(unit)
            if re.match("又?對她", verses.get(reply_unit, "")):
                reply_unit = _after(reply_unit)
            speech = verses.get(reply_unit, "")
            m = re.fullmatch(r"她(?:就)?(?:出去)?對她母親說：「[^」]+[？?]」她母親說：「([^「」？?。]+)。?」", speech)
            if m:
                outcomes[parent, m[1]] = tuple(dict.fromkeys((witnesses[0], *context, unit, reply_unit)))
    if len(actors) != 1 or len(outcomes) != 1:
        return
    (name, reply), evidence = next(iter(outcomes.items()))
    actor = binding.subject
    return [parts.Part("identity", actor, "matched" if name in draft else "missing",
                       f"{actor}請教的是{name}", evidence),
            parts.Part("relation", actor, "matched" if "母親" in draft else "missing",
                       f"{name}是她的母親", evidence),
            parts.Part("reply", name, "matched" if reply in draft else "missing",
                       f"她母親的回答是「{reply}」", evidence[-1:])]


_PAIR = re.compile(r"(?:只讀|只看|單看|僅按|僅看)[^，,？?]+[，,]除了([一-鿿‧]{2,10})[，,]"
                   r"另一(?:位|個)([^？?，,]{1,32})的人(?:叫[甚什]麼(?:名字)?|是誰)[？?]?")


def _unnamed(binding, question, verses, draft):
    refs = read_question(question).refs
    if len(refs) != 1:
        return
    ref = refs[0]
    if not ref.v_start or not ref.v_end or ref.v_end - ref.v_start > 4:
        return
    units = tuple(f"{ref.book_id}.{ref.ch}.{n}" for n in range(ref.v_start, ref.v_end+1))
    if set(verses) != set(units):
        return
    first, *rest = (verses[u] for u in units)
    # Only one participant is introduced. Restrict any continuation
    # to a later encounter, without another identification of the pair.
    event = re.escape(binding.target).replace("就跟從", "就?跟從")
    if not re.fullmatch(rf"{event}的(?:那)?兩個人，(?:一個|一位)是"
                        rf"(?:{_NAME}的(?:兄弟|弟兄|姊妹))?{binding.subject}。", first):
        return
    if rest and not re.match(r"[他她](?:先|就)?(?:找[着到著]|去找|遇見)", rest[0]):
        return
    if any(re.search("另|其一|兩|二人|跟從|同行|同去|一同|其中|同伴|也是|夥伴", t) for t in rest):
        return
    if any(not re.match(r"(?:於是|就|又)?(?:領|帶)[他她]去", t) for t in rest[1:]):
        return
    claim = f"這段經文只點名其中的{binding.subject}，沒有指明另一人的姓名"
    state = "matched" if parts._UNSURE.search(draft) else "missing"
    return [parts.Part("unnamed", binding.subject, state, claim, units)]


_FAMILY_FOLLOWUP = re.compile(
    r"(?:[，,？?](?:是?透過(?:哪一位家人|誰)有這層關係的?|中間(?:那一代|的家人)(?:叫[什甚]麼名字|是誰)))?[？?]?")


def _relationship_query(question, names):
    if len(names) != 2:
        return
    first, second = names
    # The prefix can only supply a source or title, never a second request.
    source = (r"(?:(?:只看|單看|依照|根據|按照|照|按|在)?《[^》？?]+》"
              r"(?:第?[一二三四五六七八九十百0-9]+章)?(?:裡|裏|中|記載|提到的|的家譜|裏的)?[，,]?)?"
              r"(?:猶大王|以色列王)?")
    explicit = re.fullmatch(source + rf"{first}若按(父親|母親)這邊的親屬關係來稱呼{second}"
                            r"(?:，該叫[他她][甚什]麼)?[？?]?", question)
    if explicit:
        return Binding(first, second, ("affinity",), side=explicit[1])
    for subject, target, phrase in (
        (first, second, rf"{first}(?:應該|該|要)?(?:怎麼|如何)?稱呼{second}"),
        (second, first, rf"{first}[，,]?是{second}的(?:哪一位親人|[什甚]麼人|誰)"),
    ):
        match = re.match(source + phrase, question)
        if not match:
            continue
        rest = question[match.end():]
        if _FAMILY_FOLLOWUP.fullmatch(rest):
            extra = ("intermediate",) if rest.strip("？?") else ()
            return Binding(subject, target, ("affinity", *extra))


# A parent link stores separately what is known about each end.
# "X 的兒子 Y" identifies Y's sex, never X's.
@dataclass(frozen=True)
class Parent:
    child: str
    parent: str
    unit: str
    child_role: str = ""
    parent_role: str = ""


def _parents(verses, lexicon):
    for a, b, role, unit in parts._links(verses, lexicon):
        yield Parent(b, a, unit, child_role=role)
    for unit, text in verses.items():
        for line in re.split("[；。]", text):
            if parts._NEGATIVE.search(line):
                continue
            people = kin_paths._people(line, lexicon)
            for a, b in zip(people, people[1:]):
                m = re.fullmatch(r"的(父親|母親)(?:是|名叫)?", line[a.end:b.start])
                if line[a.end:b.start] == "是" and line[b.end:] in ("的父親", "的母親"):
                    yield Parent(b.surface, a.surface, unit, parent_role=line[b.end+1:])
                if m and not line[b.end:]:
                    yield Parent(a.surface, b.surface, unit, parent_role=m[1])


_GRAND = {("父親", "父親"): "祖父", ("父親", "母親"): "祖母",
          ("母親", "父親"): "外祖父", ("母親", "母親"): "外祖母"}


def _parent_siblings(start, target, verses):
    via, side = start.parent, start.parent_role
    for u, text in verses.items():
        if kin_paths._key(u)[:2] != kin_paths._key(start.unit)[:2]:
            continue
        if parts._NEGATIVE.search(text):
            continue
        for clause in re.split("[；。]", text):
            m = re.fullmatch(rf"{target}是{via}的{_RANK}|{via}的{_RANK}(?:是|名叫)?{target}", clause)
            if not m:
                continue
            rank = m[1] or m[2]
            if rank in ("哥哥", "弟弟"):
                title = "舅舅" if side == "母親" else {"哥哥": "伯父", "弟弟": "叔父"}[rank]
            else:
                title = "阿姨" if side == "母親" else "姑姑"
            yield side, via, title, tuple(dict.fromkeys((start.unit, u)))


def _family_paths(child, target, verses, lexicon):
    groups = {}
    for link in _parents(verses, lexicon):
        groups.setdefault(kin_paths._key(link.unit)[:2], []).append(link)
    for links in groups.values():
        roles = {}
        for edge in links:
            if edge.parent_role:
                roles.setdefault(edge.parent, {})[edge.parent_role] = edge.unit
            if edge.child_role:
                roles.setdefault(edge.child, {})[kin_paths._ROLES[edge.child_role]] = edge.unit
        for start in links:
            if start.child != child or start.parent in (child, target):
                continue
            via = start.parent
            side = start.parent_role
            if side:
                rivals = {e.parent for e in links if e.child == child and e.parent_role == side}
                if len(rivals) > 1:
                    continue
                yield from _parent_siblings(start, target, verses)
            for end in links:
                if (end.child, end.parent) != (via, target):
                    continue
                for side, u in roles.get(via, {}).items():
                    for sex, v in roles.get(target, {}).items():
                        units = tuple(dict.fromkeys((start.unit, end.unit, u, v)))
                        yield side, via, _GRAND[side, sex], units


_PARENT_END = r"(?:分別|各自|各)?(?:叫[什甚]麼(?:名字)?|是誰|是哪一位)[？?]?"


def _parallel(question, names):
    if len(names) == 1:
        child, = names
        m = re.fullmatch(rf"{child}的(母親|父親)(?:和|與|、|跟)(母親|父親){_PARENT_END}", question)
        if m and m[1] != m[2]:
            return Binding(child, child, tuple("father" if x == "父親" else "mother" for x in m.groups()))
        return
    if len(names) != 2:
        return
    a, b = names
    m = re.fullmatch(rf"{a}(?:和|與|、|跟){b}(?:各自|兩人)?的(父親|母親){_PARENT_END}", question)
    if m:
        kind = "father" if m[1] == "父親" else "mother"
        return Binding(a, b, (kind, kind))


def _lookup(binding, verses, draft, lexicon):
    links = list(_parents(verses, lexicon))
    answers = []
    for child, kind in zip((binding.subject, binding.target), binding.kinds):
        role = "父親" if kind == "father" else "母親"
        parents = {edge.parent: edge.unit for edge in links
                   if edge.child == child and edge.parent_role == role}
        if len(parents) != 1:
            answers.append(parts.Part(kind, child, "unresolved", "", ()))
            continue
        parent, unit = next(iter(parents.items()))
        if parent == child or any(e.child == child and e.parent == parent and e.parent_role
                                  and e.parent_role != role for e in links):
            return
        if any(parts._NEGATIVE.search(line) and child in line and parent in line for line in verses.values()):
            return
        claim = f"{child}的{role}是{parent}"
        state = "matched" if claim in draft else "missing"
        answers.append(parts.Part(kind, child, state, claim, (unit,)))
    return answers
