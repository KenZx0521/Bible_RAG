"""Bind each requested answer to a subject and a local witness before revising a draft."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import re
from itertools import chain

from ragcommon import ids
from utils import answer_verify
from utils.kg import kin_paths, kin_series
from utils.question_refs import read_question
from utils.kg.kin_card import verse_ref


@dataclass(frozen=True)
class Part:
    kind: str
    subject: str
    state: str
    conclusion: str
    units: tuple[str, ...]


_NEGATIVE = re.compile("並非|不是|未曾|若是|假如|豈是|[？?]")


def _scope(question, verses):
    books = set(re.findall("《([^》]+)》", question))
    found = read_question(question)
    if found.rejected or len(books) > 1:
        return {}
    scoped = {}
    for u, text in verses.items():
        loc = ids.parse(u)
        if books and verse_ref(u).split()[0] not in books:
            continue
        if found.refs and not any(
            loc.book_id == r.book_id and r.ch == r.ch_end == loc.chapter and
            (r.v_start is None or (r.v_start <= loc.verse and
                                   (loc.verse_end or loc.verse) <= (r.v_end or r.v_start)))
            for r in found.refs
        ):
            continue
        scoped[u] = text
    return scoped


def _questions(question):
    # A second request can also be joined by a comma without a second question mark.
    pieces = re.split(r"[？?；;]|(?<=年長)[，,]|(?<=幾代)[，,]|(?<=幾輩)[，,]|"
                      r"[，,](?=(?:又|另外|並請|再請)(?:做|去|有|請|是|問|說|住|在|叫))", question)
    return [s.strip(" ，,。") for s in pieces if s.strip(" ，,。")]


_AGE = re.compile(r"(?:(?:誰|哪一位|哪個)(?:比較|較|更)?(?:年長|年幼|年紀大|是哥哥|是姊姊)|"
                  r"哥哥還是弟弟|弟弟還是哥哥|姊姊還是妹妹|妹妹還是姊姊)$")


def _age(q, names, verses, draft, lexicon):
    if len(names) != 2 or not _AGE.search(q):
        return
    if any(_NEGATIVE.search(text) and all(n in text for n in names) for text in verses.values()):
        return
    orders = {}
    for unit, text in verses.items():
        if _NEGATIVE.search(text):
            continue
        if any(n not in text for n in names):
            continue
        hits = {(h.start, h.end) for h in kin_paths._people(text, lexicon)}
        for a, b in (names, names[::-1]):
            rank = "(姊姊|姐姐|哥哥|弟弟|妹妹|妹子)"
            patterns = (rf"({a})的{rank}，?(?:女?先知)?({b})", rf"({b})是({a})的{rank}")
            for idx, pattern in enumerate(patterns):
                for m in re.finditer(pattern, text):
                    if not {m.span(1), m.span(3-idx)} <= hits:
                        continue
                    role = m[2+idx]
                    older, younger = (b, a) if role in ("哥哥", "姊姊", "姐姐") else (a, b)
                    orders[older, younger] = (unit, f"{b}是{a}的{role}")
    if len(orders) == 1:
        (older, younger), (unit, role) = next(iter(orders.items()))
        claim = f"{role}，{older}比{younger}年長"
        state = "matched" if f"{older}比{younger}年長" in draft or role in draft else "missing"
        if re.search(rf"{younger}比{older}(?:更|還)?年長|{older}比{younger}年幼", draft):
            state = "conflict"
        return [Part("age", younger, state, claim, (unit,))]


_RANK = {"玄孫": 4, "曾孫": 3, "孫": 2, "兒": 1, "女": 1}
_DEGREE = re.compile(r"的(玄孫|曾孫|孫|兒|女)(?:子|女)?[、，,]?")
_COUNT = re.compile(r"(?:幾|多少)(?:代|輩|世)")
_LIST = re.compile("中間|沿途|兩人之間|各代|每一代|依序|逐一")
_UNSURE = re.compile("無法|不確定|不知道|未提|沒有提|不能判|不清楚")


def _pedigrees(text, lexicon):
    """Ranks in apposition describe one descendant. Do not bridge a missing rank."""
    for sentence in re.split("[；。]", text):
        if _NEGATIVE.search(sentence):
            continue
        people = kin_paths._people(sentence, lexicon)
        for i, first in enumerate(people):
            if not sentence[first.end:].startswith(("的曾孫", "的玄孫", "的孫")):
                continue
            nodes = []
            degree = None
            for j in range(i, len(people)):
                person = people[j]
                following = people[j+1] if j+1 < len(people) else None
                tail = sentence[person.end:following.start if following else None]
                m = _DEGREE.match(tail)
                if not m:
                    break
                n = _RANK[m[1]]
                if degree is not None and degree != n+1:
                    break
                nodes.append(person.surface)
                degree = n
                if n == 1:
                    if following and tail in ("的兒子", "的女兒"):
                        yield (*nodes, following.surface)
                    elif i and re.match("的(?:兒子|女兒)(?:，|$)", tail):
                        head = people[i-1]
                        if (sentence[:head.start].endswith("名叫")
                                and re.fullmatch("，?是(?:[一-鿿]{1,6}人)?", sentence[head.end:first.start])):
                            yield (*nodes, head.surface)
                    break
                if m.end() != len(tail) or not tail.endswith(("、", "，", ",")):
                    break


def _lineages(verses, lexicon):
    for edges, up in chain(kin_series._chains(verses, lexicon), answer_verify._births(verses, lexicon)):
        line = (edges[0].source, *(edge.target for edge in edges))
        links = tuple(e.unit for e in edges)
        yield (line[::-1], links[::-1]) if up else (line, links)
    for unit, text in verses.items():
        for path in _pedigrees(text, lexicon):
            links = (unit,) * (len(path)-1)
            yield path, links
            loc = ids.parse(unit)
            nxt = f"{loc.book_id}.{loc.chapter}.{(loc.verse_end or loc.verse)+1}"
            line = verses.get(nxt, "")
            m = re.match(rf"({path[-1]}|他|她)有一個(?:兒子|女兒)，?名叫([一-鿿]{{2,8}})(?:[，。；]|$)", line)
            if m and not _NEGATIVE.search(line) and (m[1] == path[-1] or f"名叫{path[-1]}，是" in text):
                yield (*path, m[2]), (*links, nxt)


def _generations(requests, names, verses, draft, lexicon):
    if len(names) != 2:
        return
    a, b = names
    options = {}
    for nodes, links in _lineages(verses, lexicon):
        if a not in nodes or b not in nodes:
            continue
        if nodes.count(a) != 1 or nodes.count(b) != 1:
            return
        i, j = sorted((nodes.index(a), nodes.index(b)))
        path = nodes[i:j+1]
        if len(set(path)) != len(path) or not 2 <= j-i <= 10:
            return
        options[path] = tuple(dict.fromkeys(links[i:j]))
    if len(options) != 1:
        return
    path, units = next(iter(options.items()))
    older, child = path[0], path[-1]
    # A directional premise must agree with the chain independently of
    # the order requested for the list.
    query = requests[0]
    if ((re.search("往上|後人|後代|低幾", query) and a != child)
            or (re.search("往下|傳到|傳了|高幾", query) and a != older)):
        return
    if any(_NEGATIVE.search(text) and sum(n in text for n in path) >= 2 for text in verses.values()):
        return
    n = len(path)-1
    number = "零一兩三四五六七八九十"[n]
    state = "missing"
    counts = re.findall(r"(?<!每)([一二兩三四五六七八九十0-9]+)[代輩]", draft)
    if counts:
        state = "matched" if all(c in {number, str(n), number.replace("兩","二")} for c in counts) else "conflict"
    result = [Part("distance", child, state, f"{older}是{child}的祖先，兩人相隔{number}代", units)]
    if any(_LIST.search(r) for r in requests):
        order = requests[-1]
        reverse = "往上" in order or (a == child and "往下" not in order and f"從{older}" not in order)
        inner = path[1:-1]
        line = "、".join(inner[::-1] if reverse else inner)
        state = "matched" if line in draft else "missing"
        if any(f"{line}、{end}" in draft for end in (older, child)):
            state = "conflict"
        result.append(Part("intermediate", child if reverse else older, state, f"中間依序為{line}", units))
    return result


def _identities(request, verses, draft, lexicon):
    for unit, text in verses.items():
        if _NEGATIVE.search(text):
            continue
        for hit in kin_paths._people(text, lexicon):
            name = hit.surface
            if name in request or name not in draft or len(name) < 2:
                continue
            before = text[:hit.start]
            if (re.search("取|起|名字", request)
                    and re.search("(?:起|取)(?:了)?名(?:字)?(?:叫|為)?$", before)
                    and ("孩子" not in request or "孩子" in before)):
                yield name, unit


def _fathers(child, verses, lexicon):
    for u, text in verses.items():
        if _NEGATIVE.search(text):
            continue
        for person in kin_paths._people(text, lexicon):
            name = person.surface
            if name != child and any(pattern in text for pattern in (
                    f"{child}的父親{name}", f"{child}的父親是{name}", f"{name}是{child}的父親")):
                yield name, u
    # In a succession of birth clauses use the link *into* the named child.
    for edges, up in kin_series._chains(verses, lexicon):
        if not up and len(edges) >= 2:
            for edge in edges:
                if edge.target == child and edge.relation == "子女" and "母" not in verses[edge.unit]:
                    yield edge.source, edge.unit


def _identity_parent(requests, verses, draft, lexicon):
    identities = dict(_identities(requests[0], verses, draft, lexicon))
    if len(identities) != 1:
        return
    child, unit = next(iter(identities.items()))
    chapter = kin_paths._key(unit)[:2]
    local = {u:t for u,t in verses.items() if kin_paths._key(u)[:2] == chapter}
    parents = dict(_fathers(child, local, lexicon))
    if len(parents) != 1:
        return
    father, proof = next(iter(parents.items()))
    state = "matched" if f"{child}的父親是{father}" in draft else "missing"
    return [Part("identity", child, "matched", f"名字是{child}", (unit,)),
            Part("father", child, state, f"{child}的父親是{father}", (proof,))]


@dataclass(frozen=True)
class Request:
    kind: str
    text: str


def _plan(question):
    """Preserve unknown requests. A supported item cannot silently erase one."""
    for piece in _questions(question):
        if _COUNT.search(piece):
            yield Request("distance", piece)
            if _LIST.search(piece):
                yield Request("intermediate", piece)
            continue
        for kind, pattern in (
            ("age", _AGE),
            ("father_in_law", "岳父是誰"),
            ("spouse", "妻子(?:叫[什甚]麼名字|是誰)"),
            ("affinity", "稱呼"),
            ("place", "哪[裡裏兒]|何處|哪座城|甚麼地方"),
            ("time", "何時|多久|哪一年|幾年|幾歲"),
            ("quantity", "多少|幾[人個名位次]"),
            ("intermediate", _LIST),
            ("father", r"(?:生父|父親)(?:是誰|叫[甚什]麼(?:名字)?)$"),
            ("relation", "關係|親屬|的[什甚]麼人|的誰|親戚|哪一輩後人"),
            ("identity", "誰|哪一位|名字|名叫|叫[甚什]麼"),
        ):
            if re.search(pattern, piece):
                yield Request(kind, piece)
                break
        else:
            yield Request("other", piece)


def _assess(plan, names, verses, draft, lexicon):
    kinds = [request.kind for request in plan]
    texts = [request.text for request in plan]
    solved = None
    if kinds == ["father_in_law", "spouse"]:
        solved = _spouse_pair(texts, names, verses, draft, lexicon)
    if kinds == ["identity", "quantity"]:
        solved = _open_list(texts, verses, draft, lexicon)
    if kinds == ["relation", "intermediate"]:
        solved = _grandchild(texts[0], names, verses, draft, lexicon)
    if kinds in (["distance"], ["distance", "intermediate"]):
        solved = _generations(texts, names, verses, draft, lexicon)
    if (kinds == ["identity", "father"] and re.fullmatch(
            r"(?:他|她|孩子|這個人)的?(?:生父|父親)(?:是誰|叫[甚什]麼(?:名字)?)", texts[1])):
        solved = _identity_parent(texts, verses, draft, lexicon)
    if solved and [part.kind for part in solved] == kinds:
        return solved
    parts = []
    for request in plan:
        proof = None
        if request.kind == "age":
            proof = _age(request.text, names, verses, draft, lexicon)
        elif request.kind == "affinity":
            proof = _affinity(request.text, names, verses, draft, lexicon)
        parts.extend(proof or [Part(request.kind, "", "unresolved", "", ())])
    return parts


def check(question, draft, sources, lexicon):
    audit = dict(draft_sha=hashlib.sha256(draft.encode()).hexdigest(), status="unchecked", parts=[])
    verses = kin_paths.verses_for(sources, set(), None)
    if not verses:
        return draft, audit
    verses = _scope(question, verses)
    plan = list(_plan(question))
    names = tuple(dict.fromkeys(h.surface for h in kin_paths._people(
        re.sub("《[^》]+》", "", question), lexicon)))
    # A quotation can reproduce the evidence even when the conclusion contradicts it.
    claims = re.sub(r"「[^「」\n]+」|【[^【】\n]+】", "", draft).replace("**", "")
    parts = _assess(plan, names, verses, claims, lexicon)
    if not parts:
        return draft, audit
    audit["parts"] = [asdict(p) for p in parts]
    if any(p.state == "unresolved" for p in parts):
        audit["status"] = "unresolved"
        return draft, audit
    if all(p.state == "matched" for p in parts):
        audit["status"] = "kept"
        return draft, audit
    audit["status"] = "corrected"
    return "\n".join(p.conclusion + "。" + "".join(f"【{verse_ref(u)}】" for u in p.units)
                     for p in parts), audit


def _affinity(request, names, verses, draft, lexicon):
    if len(names) != 2:
        return
    actor, relative = names
    if not re.search(rf"{actor}(?:娶妻以?後[，,]?)?(?:應該|該|要)?(?:怎麼|如何)?稱呼{relative}$", request):
        return
    evidence = {}
    for unit, text in verses.items():
        if not all(n in text for n in names) or _NEGATIVE.search(text):
            continue
        hits = {(p.start, p.end) for p in kin_paths._people(text, lexicon)}
        for groom, parent in (names, names[::-1]):
            pattern = rf"({groom})娶了?(?:[一-鿿]{{2,8}}的?兒子)?({parent})的女兒(?:[一-鿿]{{2,8}})?[作為]妻"
            for m in re.finditer(pattern, text):
                if {m.span(1), m.span(2)} <= hits:
                    evidence["岳父" if actor == groom else "女婿"] = unit
    if len(evidence) == 1:
        title, unit = next(iter(evidence.items()))
        claim = f"{relative}是{actor}的{title}"
        return [Part("affinity", actor, "matched" if claim in draft else "missing", claim, (unit,))]
    if not evidence and (units := _paternal_aunt(actor, relative, verses, lexicon)):
        claim = f"按這段家譜，{relative}是{actor}的姑姑"
        return [Part("affinity", actor, "matched" if "姑姑" in draft else "missing", claim, units)]


def _links(verses, lexicon):
    """The role belongs to the child. Only join two named links in the same chapter."""
    for unit, text in verses.items():
        for clause in re.split("[；。]", text):
            if _NEGATIVE.search(clause):
                continue
            people = kin_paths._people(clause, lexicon)
            for a, b in zip(people, people[1:]):
                if a.surface == b.surface:
                    continue
                link = clause[a.end:b.start]
                if hit := re.fullmatch("的(兒子|女兒)(?:是|名叫)?", link):
                    yield a.surface, b.surface, hit[1], unit
                elif link == "是" and clause[b.end:] in ("的兒子", "的女兒"):
                    yield b.surface, a.surface, clause[b.end+1:], unit


def _grandchild(request, names, verses, draft, lexicon):
    if len(names) != 2:
        return
    child, ancestor = names
    if not re.search(rf"{child}[，,]?(?:是{ancestor}的|從{ancestor}這邊算是他[的])", request):
        return
    links = list(_links(verses, lexicon))
    proofs = {}
    for parent, descendant, sex, u in links:
        if descendant != child or parent == ancestor:
            continue
        for top, middle, branch, v in links:
            if (top, middle) != (ancestor, parent) or kin_paths._key(u)[:2] != kin_paths._key(v)[:2]:
                continue
            title = {("兒子","兒子"):"孫子", ("女兒","兒子"):"外孫",
                     ("兒子","女兒"):"孫女", ("女兒","女兒"):"外孫女"}[branch, sex]
            proofs[title, middle] = tuple(dict.fromkeys((v, u)))
    if len(proofs) == 1:
        (role, middle), units = next(iter(proofs.items()))
        conclusion = f"{child}是{ancestor}的{role}，相隔兩代"
        return [Part("relation", child, "matched" if conclusion in draft else "missing", conclusion, units),
                Part("intermediate", child, "matched" if middle in draft else "missing", f"中間依序為{middle}", units)]


def _open_list(requests, verses, draft, lexicon):
    """An explicit remainder in a complete, bounded passage leaves the total open."""
    question, count = requests
    scope = read_question(question)
    if len(scope.refs) != 1 or not re.search("能|可否|可以|是否", count):
        return
    r = scope.refs[0]
    if not r.v_start or not r.v_end or r.v_end-r.v_start > 8:
        return
    numbers = set()
    for unit in verses:
        loc = ids.parse(unit)
        numbers.update(range(loc.verse, (loc.verse_end or loc.verse)+1))
    if numbers != set(range(r.v_start, r.v_end+1)):
        return
    omitted = re.search(r"除了?(?:[兩二三四五]位)?([一-鿿]{2,8})[，,]", question)
    group = re.search("婦女|門徒|使徒|弟兄|僕人|姊妹", count)
    if not omitted or not group or not re.search("還有誰|另有誰", question):
        return
    joined = " ".join(verses.values())
    # A separate group (e.g. the recipients of a report) may be numbered.
    for m in re.finditer("[零一二三四五六七八九十百千萬兩0-9]+(?:個|名|位|人|群|班)", joined):
        noun = re.match("婦女|門徒|使徒|弟兄|僕人|姊妹", joined[m.end():])
        if not noun or noun[0] == group[0]:
            return
    if re.search("另有|共計|合計", joined):
        return
    for unit, text in verses.items():
        marker = re.search(rf"[，、](?:還有|以及|和)(?:與[他她]們在一處的|其他的?|同行的){group[0]}", text)
        if not marker or omitted[1] not in text or _NEGATIVE.search(text):
            continue
        before = text[:marker.start()]
        listed = {h.surface for h in kin_paths._people(before, lexicon)
                  if not before[h.end:].startswith("的")}
        if omitted[1] not in listed:
            continue
        listed.remove(omitted[1])
        if len(listed) != 1:
            continue
        name = listed.pop()
        if name not in draft:
            continue
        return [Part("identity", name, "matched", f"另有{name}被點名", (unit,)),
                Part("quantity", group[0], "matched" if _UNSURE.search(draft) else "missing",
                     f"經文還提到其他{group[0]}，僅憑這段無法確定總人數", tuple(verses))]


def _paternal_aunt(child, relative, verses, lexicon):
    """A sister in a genealogical sibling list, followed by her brother's sons."""
    candidates = {}
    for unit, text in verses.items():
        if relative not in text or _NEGATIVE.search(text):
            continue
        listed = re.fullmatch(
            rf"[一-鿿]{{2,8}}(?:生了?|的兒子是)([一-鿿、]+)，和他們的(?:妹子|妹妹|姊姊){relative}。", text)
        if not listed:
            continue
        brothers = listed[1].split("、")
        if len(brothers) < 2 or relative in brothers or child in brothers:
            continue
        for u, line in verses.items():
            if kin_paths._key(unit)[:2] != kin_paths._key(u)[:2] or _NEGATIVE.search(line):
                continue
            for brother in brothers:
                if not kin_series._name(brother, lexicon):
                    continue
                sons = re.fullmatch(rf"{brother}的兒子是([一-鿿、]+)。", line)
                if sons and child in sons[1].split("、"):
                    candidates[brother] = (unit, u)
    if len(candidates) == 1:
        return next(iter(candidates.values()))


def _spouse_pair(texts, names, verses, draft, lexicon):
    """Only a specific, fully available verse permits a claim of non-disclosure."""
    refs = read_question(texts[0]).refs
    if len(names) != 1 or len(verses) != 1 or len(refs) != 1:
        return
    if not refs[0].v_start or refs[0].v_start != refs[0].v_end:
        return
    actor = names[0]
    if not re.search(rf"{actor}的岳父是誰嗎?$", texts[0]) or not re.fullmatch(
            r"(?:那|那麼)?他的妻子(?:叫[什甚]麼名字|是誰)", texts[1]):
        return
    unit, text = next(iter(verses.items()))
    if _NEGATIVE.search(text) or text.count("女婿") != 1:
        return
    # A subsequent son marrying is not the subject's own marriage.
    if re.search(r"妻子|妻名|妻是|妻叫|妻[一-鿿]|名叫|女兒(?!為妻|作妻)[一-鿿]{2,}|(?:他|"+actor+")娶", text):
        return
    actors = kin_paths._people(text, lexicon)
    for hit in actors:
        parent = hit.surface
        if parent == actor or not text[hit.end:].startswith("的女婿"):
            continue
        if not re.search(rf"(?:{actor}|與{actor}結盟；因他)是(?:[一-鿿]{{2,8}}的兒子，)?$", text[:hit.start]):
            continue
        first = f"{actor}的岳父是{parent}"
        wrong = f"{parent}的妻" in draft
        return [Part("father_in_law", actor, "matched" if first in draft else "missing", first, (unit,)),
                Part("spouse", actor, "conflict" if wrong else "missing",
                     f"這一節沒有交代{actor}妻子的名字", (unit,))]
