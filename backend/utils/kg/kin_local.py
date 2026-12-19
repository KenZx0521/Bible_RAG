"""Proofs from explicit local wording, independent of the completeness of the graph.

Never join occurrences of the same name across verses. Only answer a whole
question, and require the same conclusion from all usable occurrences.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
import re

from ragcommon.routing import RoutingLexicon
from utils.kg import kin_calc, kin_people, kin_read
from utils.kg.kin_card import KinCard, verse_ref
from utils.kg.kin_descriptions import RELATION

_NAME = r"[一-鿿‧]{2,10}"
_STOP = r"(?=$|[；，。、：！]|回答|作|為|都|和|與)"
_TITLES = "兒子|女兒|孫女|孫子|妻子|丈夫|哥哥|弟弟|妹妹|姊姊|姐姐|父親|母親"


@dataclass(frozen=True)
class Pair:
    left: str
    right: str
    directed: bool
    office: str = ""
    middle: bool = False


def _parse(q: str, lexicon: RoutingLexicon) -> Pair | None:
    ends = kin_people.read_question(q, lexicon).ends
    if len(ends) != 2:
        return None
    a, b = (e.surface for e in ends)
    if not all(re.fullmatch(_NAME, n) for n in (a, b)):
        return None
    pair = re.fullmatch(rf"(?:({_NAME}人的首領|{_NAME}支派的首領))?{a}[與和跟及]{b}" + RELATION, q)
    if pair:
        return Pair(a, b, False, pair[1] or "")
    direction = re.fullmatch(rf"{a}是{b}的(?:[什甚]麼人|誰|哪一位親屬)[？?]?"
                             r"(?:[，,]?(中間|在他們之間的)(?:一代|那一代)(?:叫[什甚]麼名字|是誰)[？?]?)?", q)
    if direction:
        return Pair(a, b, True, middle=bool(direction[1]))
    return None


def _evidence(pair: Pair, text: str, lexicon: RoutingLexicon):
    a, b = pair.left, pair.right
    if not all(kin_read.writes(n, text, lexicon) for n in (a, b)):
        return
    # Reject partial matches such as 拿單 within 約拿單 even if both occur.
    spans = {(h.start, h.end) for h in kin_people.names_read(text, lexicon)}
    def named(match, *groups):
        return all(match.span(i) in spans for i in groups)

    for child, parent in ((a, b), (b, a)):
        if not pair.middle and (not pair.directed or child == a):
            office = rf"(?:作|為){pair.office}" if pair.office else ""
            for m in re.finditer(rf"({parent})的({_TITLES})(?:是|名叫)?({child}){office}" + _STOP, text):
                if named(m, 1, 3):
                    yield f"{child}是{parent}的{m[2]}。"
            if not pair.office:
                for m in re.finditer(rf"({child})(?:是|為)({parent})的({_TITLES})" + _STOP, text):
                    if named(m, 1, 2):
                        yield f"{child}是{parent}的{m[3]}。"
                for m in re.finditer(rf"(?:妻子|女兒|兒子)(?:名叫)?({child})，是({parent})的(孫女|孫子|女兒|兒子)" + _STOP, text):
                    if named(m, 1, 2):
                        yield f"{child}是{parent}的{m[3]}。"
        if pair.office:
            continue
        # Parent is explicitly male only if the text also calls him a son.
        for m in re.finditer(rf"({_NAME})的兒子({child})[；，。]\1是({parent})的兒子"
                             rf"[；，。](?:\3是{_NAME}的兒子|\3是{_NAME}的父親)", text):
            if not named(m, 1, 2, 3) or m[1] in (a, b):
                continue
            relation = f"{child}是{parent}的孫子" if child == a else f"{parent}是{child}的祖父"
            yield f"{relation}，中間一代是{m[1]}。"

    if pair.middle or pair.office:
        return
    for match in re.finditer(r"的(兒子|女兒)(?:是|有)?([^；，。：「」]+)", text):
        # Only accept lists of independent names. A trailing verb does not
        # become part of the final name or qualify an earlier one.
        group = re.split("都(?:嫁|是)|全都", match[2])[0]
        children = group.rstrip("、").split("、")
        if len(children) < 2 or len(set(children)) != len(children):
            continue
        begin = match.start(2)
        for child in children:
            if (begin, begin+len(child)) not in spans:
                break
            begin += len(child)+1
        else:
            if a in children and b in children and not pair.directed:
                term = "兄弟" if match[1] == "兒子" else "姊妹"
                yield f"{a}和{b}是{term}。"
            # This particular list, not an earlier family in the chapter.
            if not text[match.end():].startswith(("；", "，", "。")):
                continue
            pronoun = "他們" if match[1] == "兒子" else "她們"
            relative = re.match(rf"[；，。]{pronoun}的(妹子|妹妹|弟弟|哥哥|姊姊)(?:名叫|是)?({_NAME})" + _STOP,
                                text[match.end():])
            if not relative:
                continue
            who = relative[2]
            if who in children or who not in (a, b):
                continue
            other = b if who == a else a
            if other not in children:
                continue
            term = relative[1].replace("妹子", "妹妹")
            if who == a:
                yield f"{who}是{other}的{term}。"
            else:
                male = match[1] == "兒子"
                reverse = ("哥哥" if male else "姊姊") if term in ("妹妹", "弟弟") else ("弟弟" if male else "妹妹")
                yield f"{other}是{who}的{reverse}。"


def prove(question: str, results: list[dict], lexicon: RoutingLexicon) -> KinCard | None:
    """Use a verse as a witness, without manufacturing a graph edge or node."""
    pair = _parse(question.strip(), lexicon)
    if not pair:
        return None
    found = {}
    # Direction selects wording, not which occurrence of a name to trust.
    either = replace(pair, directed=False)
    alternatives = set()
    for result in results:
        for verse in kin_read.verses_of(result):
            if pair.left not in verse.text or pair.right not in verse.text:
                continue
            if re.search(r"不是|並非|豈是|難道|[？?]", verse.text):
                return None
            for conclusion in _evidence(pair, verse.text, lexicon):
                found.setdefault(conclusion, verse)
            if pair.directed:
                alternatives.update(_evidence(either, verse.text, lexicon))
    if len(found) != 1 or alternatives.difference(found):
        return None
    answer, verse = next(iter(found.items()))
    return KinCard(text=f"「{verse.text}」【{verse_ref(verse.unit)}】\n答案：{answer}",
                   lines=2, evidence=(verse.unit,), read_by=kin_calc.CALCULATED)
