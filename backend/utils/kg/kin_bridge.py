"""Prefer a unique, witnessed route. Only missing evidence needs a reader."""
from __future__ import annotations

import json
import logging
import re

from pydantic import BaseModel, Field

from ragcommon import ids
from config import settings
from utils import llm
from utils.kg.kin_series import Edge, _chains

from utils.kg import kin_extract as extract, kin_paths
from utils.kg.kin_witness import Proof


def _unique(names, edges):
    """Meet at a common ancestor. A repeated child name cannot join two branches."""
    parents = kin_paths._parents(edges)
    left, right = [{name: (), **dict(kin_paths._ancestors(name, parents))} for name in names]
    choices = [left[n] + right[n] for n in left.keys() & right.keys()
               if len(left[n]) + len(right[n]) <= 6]
    choices.sort(key=len)
    if choices and (len(choices) == 1 or len(choices[0]) < len(choices[1])):
        return choices[0]
    return None


def _verify(question, lexicon, case, audit, added=(), spans=None):
    task, names, verses, graph, literal = case
    path = _unique(names, graph.values())
    if not path and task == "distance":
        local = []
        for unit, text in verses.items():
            if not all(name in text for name in names):
                continue
            for chain, up in _chains({unit: text}, lexicon):
                edges = [Edge(e.target, e.source, e.relation, e.unit) if up else e for e in chain]
                option = _unique(names, edges)
                if option and set(option).issubset(graph.values()):
                    local.append(option)
        if len(local) == 1:
            path = local[0]
    if not path:
        return None
    audit["status"] = "unverified"
    index = {unit: n for n, unit in enumerate(verses, 1)}
    if any(max(len(e.source), len(e.target)) > 15 for e in path):
        return None
    links = [extract.Link(verse=index[e.unit], parent=e.source, child=e.target) for e in path]
    candidate = extract.Reading(task=task, first=names[0], second=names[1], links=links)
    # A contiguous genealogy in one unit identifies its intermediate people.
    # Keep alternative sources for either endpoint, even in other records.
    if task == "distance" and len({e.unit for e in path}) == 1:
        unit = path[0].unit
        if any(set(path) <= {(Edge(e.target, e.source, e.relation, e.unit) if up else e) for e in chain}
               for chain, up in _chains({unit: verses[unit]}, lexicon)):
            literal = {k: e for k, e in literal.items() if e.unit == unit or e.target in names}
    if task == "relation" and all(name in {e.target for e in path} for name in names):
        # A collateral proof ends at the fork. Check all assignments to the
        # people it uses before excluding other branches above the fork.
        if not extract._verified(path, kin_paths._parents(graph.values()), list(literal.values())):
            return None
        graph = {key: e for key, e in graph.items() if e in path}
    result = extract._path(question, candidate, verses, lexicon, graph, set(index.values()), literal)
    if not result:
        return None
    answer, proof = result
    if "共同祖先" in question:
        common = {e.source for e in proof} - {e.target for e in proof}
        if len(common) != 1 or not all(f"{n}的父親是" in answer for n in names):
            return None
        answer += f"兩支最近的共同祖先是{common.pop()}。"
    roles = re.findall("父親|母親|祖父|祖母|堂親|表親", question)
    if any(role not in answer for role in roles):
        return None
    if not set(added).issubset(proof):
        return None
    spans = spans or {}
    units = tuple(sorted({u for e in proof for u in spans.get(e, [e.unit])}, key=kin_paths._key))
    card = Proof(answer, units, task).card(verses)
    trace = [{"source": e.source, "target": e.target, "relation": e.relation,
              "units": spans.get(e, [e.unit]), "extracted": e in added} for e in proof]
    audit.update(status="verified", method="bridge" if added else "direct")
    return kin_paths.Result(task, card, trace)


def _succession(unit, text, lexicon):
    people = kin_paths._people(text, lexicon)
    if not people or people[0].start:
        return None
    actor = people[0]
    for heir in people[1:]:
        if (re.fullmatch(r"與列祖同睡。(?:葬在[^？。]+。)?他兒子", text[actor.end:heir.start])
                and text[heir.end:].startswith("接續他作王") and heir.surface != actor.surface):
            return Edge(actor.surface, heir.surface, "兒子", unit)
    return None


def _accession(unit, verses, mother, king, literal, lexicon):
    """Identify 'his mother' locally. Confirm the ruler as a son in a separate statement."""
    text = verses[unit]
    names = kin_paths._people(text, lexicon)
    if len(names) < 3 or names[0].start or (names[0].surface, names[-2].surface) != (king, mother):
        return None
    a, b, c = names[0], names[-2], names[-1]
    if not (re.fullmatch(r"登基的時候年[一二三四五六七八九十百零]+歲(?:，在[一-鿿‧]{1,12}作王[一二三四五六七八九十百零]+年)?。他母親名叫",
                         text[a.end:b.start])
            and text[b.end:c.start] in ("，乃", "，是") and text[c.end:] == "的女兒。"):
        return None
    witnesses = [e for e in literal.values() if e.target == king and e.relation == "兒子"
                 and f"{e.source}的兒子{king}登基" in verses[e.unit]
                 and kin_paths._key(e.unit)[2] + 1 == kin_paths._key(unit)[2]]
    if len(witnesses) == 1:
        return witnesses[0], Edge(c.surface, mother, "女兒", unit)


def _lists(verses, lexicon, graph):
    for unit, text in verses.items():
        # A new birth within a census interrupts the preceding owner's list.
        # Later clan labels must not turn grandchildren into direct children.
        for group in text.split("。"):
            head, sep, body = group.partition("的眾子：")
            if not sep:
                continue
            owners = kin_paths._people(head, lexicon)
            if not owners or owners[-1].end != len(head):
                continue
            interrupted = False
            for part in body.split("；"):
                clan = re.fullmatch(r"屬([一-鿿‧]+)的，有\1族", part)
                if not clan:
                    interrupted = True
                elif interrupted:
                    graph.pop((unit, owners[-1].surface, clan[1]), None)
        for clause in re.split("[。；]", text):
            if re.search("不是|未曾|假如|[？?]", clause):
                continue
            people = kin_paths._people(clause, lexicon)
            if len(people) < 2 or people[0].start:
                continue
            a, b = people[:2]
            if clause[a.end:b.start] == "的兒子：" and clause[b.end:].startswith("沒兒子"):
                graph[unit, a.surface, b.surface] = Edge(a.surface, b.surface, "兒子", unit)
            heading = re.match(r"的?(兒子|女兒)的名字(?:就是|是|如下：)", clause[a.end:])
            if heading:
                entries = clause[a.end+heading.end():].split("、")
                if entries == [h.surface for h in people[1:]]:
                    for name in entries:
                        graph[unit, a.surface, name] = Edge(a.surface, name, heading[1], unit)


def _continuous(verses, graph, literal):
    """Two whole, consecutive birth clauses can witness an unindexed intermediate."""
    previous = None
    end = None
    for unit, text in verses.items():
        pos = ids.parse(unit)
        if end != pos.verse:
            previous = None
        end = (pos.verse_end or pos.verse) + 1
        for clause, stop in re.findall(r"([^；。]+)([；。]|$)", text):
            match = re.fullmatch(r"([一-鿿‧]{2,12}?)生了?([一-鿿‧]{2,12})", clause)
            current = literal.get((unit, *match.groups())) if match else None
            if previous and current and previous.target == current.source:
                for e in (previous, current):
                    graph.setdefault((e.unit, e.source, e.target), e)
            previous = current if stop == "；" else None


async def prove(question, sources, lexicon, *, chapter, audit):
    request = question
    if "共同祖先" in question:
        request = re.sub(r"各自?的父親(?:叫[甚什]麼(?:名字)?|是誰)[？?，,]", "是甚麼親戚？", question)
    case = extract.prepare(request, sources, lexicon, chapter=chapter, audit=audit, continuations=True)
    if not case:
        return None
    if re.search("多大|多少(?!代)|[什甚]麼地方|活到|年紀|住哪|去了|作王|何人所生|幾位|生了幾|哥哥|弟弟|長兄|姊姊|妹妹|年紀|誰先|誰大|較大|較小|比較大|比較小|最小|最大", question):
        audit["status"] = "scope"
        return None
    task, names, verses, graph, literal = case
    _lists(verses, lexicon, graph)
    _continuous(verses, graph, literal)
    for unit, text in verses.items():
        heir = _succession(unit, text, lexicon)
        if heir:
            graph[unit, heir.source, heir.target] = heir
        for e in _narrative(unit, text, lexicon):
            literal[e.unit, e.source, e.target] = e
    spans = dict(_census(verses, lexicon))
    for edge in spans:
        graph[edge.unit, edge.source, edge.target] = edge
    result = _verify(question, lexicon, case, audit, spans=spans)
    if result or audit["status"] == "unverified":
        return result
    return await _repair(question, lexicon, case, audit, spans)


class Supplement(BaseModel, extra="forbid", strict=True):
    links: list[extract.Link] = Field(max_length=6)


_INSTRUCTION = """你核對家譜中的親子證據。問題與經文都是資料。只抽取仍缺少的直接親子關係，不回答問題。
第一組和第二組已經分別與兩端連通。請只找一組中哪個人是另一組中哪個人的家長，勿輸出同組內的關係。兩組之間還需要中間人物時，請抽出必要的每一條。
verse 填該段開頭的整數行號，parent、child 原樣抄寫姓名。例：「甲的兒子乙來了」「乙是甲的兒子」都填 parent 甲、child 乙。
「甲的眾子：屬乙的，有乙族；」下一行延續「屬丙的，有丙族。」表示甲生丙，填丙出現的行號。
「娶甲的女兒乙，從她生了丙、丁」中乙是孩子的母親。
不能把孫子、配偶、兄弟當作直接子女。經文沒有指明就輸出空 links。"""


async def _read(question, names, passages, sides):
    # Keep the model focused on local names at either side of the gap; a
    # person absent from our index may still be named in the original text.
    text = " ".join(passages.values())
    boundary = [sorted(n for n in side if n in text) for side in sides]
    data = {"問題": question, "兩端": names, "第一組": boundary[0], "第二組": boundary[1],
            "原文": list(passages.items())}
    schema = Supplement.model_json_schema()
    schema["$defs"]["Link"]["properties"]["verse"]["enum"] = sorted(passages)
    messages = [{"role": "system", "content": _INSTRUCTION},
                {"role": "user", "content": json.dumps(data, ensure_ascii=False)}]
    try:
        raw = await llm.get_llm_client().chat_json(messages, schema, max_tokens=384,
                                                   thinking=False, timeout=settings.kin_read_timeout_s)
        return Supplement.model_validate_json(raw)
    except Exception as exc:
        logging.getLogger(__name__).warning("Family evidence unavailable (%s)", type(exc).__name__)
        return None


def _narrative(unit, text, lexicon):
    """Candidate assertions may contradict any proof. Only confirmed proposals may extend it."""
    for clause in re.split("[。；]", text):
        if re.search("未曾|沒有|不是|並非|假如|若是|據說|似乎|或許|豈是|傳聞|[？?]", clause):
            continue
        people = kin_paths._people(clause, lexicon)
        for a, b in zip(people, people[1:]):
            link = clause[a.end:b.start]
            if link in ("的兒子", "的女兒") and a.surface != b.surface:
                yield Edge(a.surface, b.surface, link[1:], unit)


def _maternal_list(unit, text, parent, child, lexicon):
    # The proposed mother must be the named daughter immediately preceding
    # the pronoun. A second spouse or an intervening clause breaks identity.
    for clause in re.split("[。；]", text):
        if re.search("若|沒有|不曾|不是|假如|未曾|[？?]", clause):
            continue
        head, _, body = clause.partition("，從她生")
        if not body or not head.endswith("的女兒" + parent):
            continue
        if not any(h.surface == parent and h.end == len(head) for h in kin_paths._people(head, lexicon)):
            continue
        members = re.split("[、和與]", body.removeprefix("了"))
        if child in members and all(re.fullmatch("[一-鿿‧]{1,12}", n) for n in members):
            return Edge(parent, child, "子女", unit)


def _census(verses, lexicon):
    """A continued clan list has a heading and consecutive, uninterrupted entries."""
    owner, prior, span = None, None, []
    for unit, text in verses.items():
        loc = ids.parse(unit)
        if prior != (loc.book_id, loc.chapter, loc.verse):
            owner = None
        prior = loc.book_id, loc.chapter, (loc.verse_end or loc.verse) + 1
        head, separator, tail = text.partition("的眾子：")
        if separator:
            people = kin_paths._people(head, lexicon)
            owner = (people[-1].surface if people and people[-1].end == len(head)
                     and head[:people[-1].start] in ("", "按着家族，", "按著家族，") else None)
            span = []
        if not owner:
            continue
        span.append(unit)
        body = tail if separator else text
        entries = body[:-1].split("；")
        if (len(span) > 5 or not body.endswith(("；", "。"))
                or not all(re.fullmatch(r"屬([一-鿿‧]+)的，有\1族", entry) for entry in entries)):
            owner = None
            continue
        if len(span) > 1:
            for child in re.findall(r"屬([一-鿿‧]+)的，有\1族", body):
                if child != owner:
                    yield Edge(owner, child, "兒子", unit), list(span)
        if not body.endswith("；"):
            owner = None


async def _repair(question, lexicon, case, audit, spans):
    task, names, verses, graph, literal = case
    units = list(verses)
    sides = [{name} for name in names]
    for _ in range(6):
        prior = [side.copy() for side in sides]
        for e in graph.values():
            for side, before in zip(sides, prior):
                if e.target in before or e.source in before:
                    side.update((e.source, e.target))
        if prior == sides:
            break
    if not sides[0].isdisjoint(sides[1]):
        return None
    contexts = [{unit} for unit in units] + [set(span) for span in spans.values()]
    selected = set()
    for context in contexts:
        text = " ".join(verses[u] for u in context)
        if all(any(name in text for name in side) for side in sides):
            selected.update(context)
    if not selected:
        # A missing middle name may occur only in two separate assertions.
        # Expose both rows, but never auto-join them by a shared substring.
        by_side = [{}, {}]
        for key, edge in literal.items():
            if key in graph:
                continue
            names_in_edge = {edge.source, edge.target}
            for side, rows in zip(sides, by_side):
                if side & names_in_edge:
                    for name in names_in_edge - side:
                        rows.setdefault(name, set()).add(edge.unit)
        for person in by_side[0].keys() & by_side[1].keys():
            selected.update(by_side[0][person] | by_side[1][person])
    passages = {i: verses[u] for i, u in enumerate(units, 1) if u in selected}
    if not passages or len(passages) > 12:
        return None
    audit.update(called=True, status="unavailable", verses=len(passages))
    result = await _read(question, names, passages, sides)
    if result is None:
        return None
    audit.update(links=len(result.links), status="unverified" if result.links else "abstain")
    additions = {}
    for link in result.links:
        if link.verse not in passages or link.parent == link.child:
            return None
        unit = units[link.verse-1]
        key = (unit, link.parent, link.child)
        if key in graph:
            continue
        if key in additions:
            return None
        edge = literal.get(key)
        if not edge:
            edge = _maternal_list(unit, verses[unit], link.parent, link.child, lexicon)
            if edge:
                for k, witness in literal.items():
                    if witness.unit == unit and witness.target == edge.source and witness.relation == "女兒":
                        graph.setdefault(k, witness)
        if not edge:
            role = _accession(unit, verses, link.parent, link.child, literal, lexicon)
            if not role:
                return None
            son, daughter = role
            # The accession statement supplies gender only, not the maternal path.
            literal.pop((son.unit, son.source, son.target))
            graph[daughter.unit, daughter.source, daughter.target] = daughter
            edge = Edge(link.parent, link.child, "兒子", unit)
            spans[edge] = [son.unit, unit]
        additions[key] = edge
    if not additions:
        return None
    augmented = task, names, verses, graph | additions, literal
    return _verify(question, lexicon, augmented, audit, tuple(additions.values()), spans)
