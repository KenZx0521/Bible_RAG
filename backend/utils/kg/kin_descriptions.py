"""Resolve the people a kinship question describes using retrieved verses."""

import re
from dataclasses import dataclass
from typing import Literal

from ragcommon import ids
from ragcommon.routing import RoutingLexicon
from utils.kg import kin_people, kin_read

RELATION = (r"(?:之間)?[，,]?(?:在血緣上)?(?:[是有][什甚]麼(?:親屬|血緣)?關係"
            r"|的?(?:親屬|血緣)關係(?:為何|是[什甚]麼))[？?]?")
NAME = r"[一-鿿‧]{1,12}"
_LIST = re.compile(rf"(?:^|[，。；：])({NAME})的(兒子|女兒)是([^，。；：]+)")
_ONLY = r"(?:只|光|單)(?:靠|憑|看|從)"


@dataclass(frozen=True)
class ListQuestion:
    """An inference about a list in the retrieved text, without an identity join."""
    kind: Literal["age", "mother", "next"]
    first: str
    second: str = ""
    parent: str = ""
    child_word: str = ""
    book: str = ""

    def verify(self, verses: dict[str, str], lexicon: RoutingLexicon) -> tuple[str, str, str] | None:
        book = _book(self.book, lexicon) if self.book else None
        successors = {}
        for unit, text in verses.items():
            if self.book and ids.parse(unit).book_id != book:
                continue
            for m in _LIST.finditer(text):
                if self.parent and (m[1], m[2]) != (self.parent, self.child_word):
                    continue
                children = re.split("[、和與]", m[3])
                if (len(set(children)) != len(children) or self.first not in children
                        or not kin_read.writes(self.first, text, lexicon)):
                    continue
                pos = children.index(self.first)
                if self.kind == "next":
                    if pos + 1 == len(children) or not kin_read.writes(children[pos + 1], text, lexicon):
                        return None
                    successors[children[pos + 1]] = unit
                    continue
                if self.second not in children or not kin_read.writes(self.second, text, lexicon):
                    continue
                if self.kind == "mother":
                    fact = f"名單將{self.first}和{self.second}都列為{self.parent}的{self.child_word}。"
                    return unit, fact, "不能。僅憑兩人同列在一位家長的名下，不能確定是否同母。"
                if pos < children.index(self.second):
                    fact = f"經文列出{m[1]}的{m[2]}時，{self.first}排在{self.second}之前。"
                    return unit, fact, "不能。家譜的列名順序本身不足以確定長幼。"
        if len(successors) == 1:
            sibling, unit = next(iter(successors.items()))
            term = "兄弟" if self.child_word == "兒子" else "姊妹"
            fact = f"{self.parent}的{self.child_word}名單依序列出{self.first}、{sibling}。"
            return unit, fact, f"緊接在{self.first}之後的是{sibling}，兩人是{term}。"
        return None


@dataclass(frozen=True)
class Sons:
    father: str
    second: str
    other_father: str


@dataclass(frozen=True)
class Pair:
    left: str
    right: str
    left_unit: str = ""
    right_unit: str = ""
    facts: tuple[tuple[str, str], ...] = ()
    family: str = ""
    prefix: str = ""
    chapter_start: tuple[str, str] | None = None
    sons: Sons | None = None
    directed: bool = False


def _book(title: str, lexicon: RoutingLexicon) -> str | None:
    return next((b.book_id for b in lexicon.books if b.full_name == title), None)


def _near(unit: str, offset: int) -> str:
    ref = ids.parse(unit)
    return ids.slot_key(ref.book_id, ref.chapter, ref.verse + offset)


@dataclass(frozen=True)
class Visit:
    visitor: str
    place: str
    father: str
    other: str

    def resolve(self, verses: dict[str, str], lexicon: RoutingLexicon) -> Pair | None:
        event = f"{self.visitor}帶着{self.father}的妻子和兩個兒子來到{self.place}"
        units = [u for u, t in verses.items() if event in t and ids.parse(u).verse > 3]
        priests = [(u, m[1]) for u, t in verses.items()
                   if (m := re.search(rf"(?:^|[。，]){self.other}、{NAME}在他們的父親({NAME})面前供祭司的職分", t))]
        if len(units) != 1 or len(priests) != 1:
            return None
        arrival = units[0]
        wife, first, second = (_near(arrival, i) for i in (-3, -2, -1))
        mother = re.search(rf"{self.father}的妻子({NAME})，", verses.get(wife, ""))
        if not mother:
            return None
        a = re.search(rf"{mother[1]}的兩個兒子，一個名叫({NAME})，", verses.get(first, ""))
        b = re.match(rf"一個名叫({NAME})，", verses.get(second, ""))
        if not a or not b or len({a[1], b[1], self.other}) != 3:
            return None
        priest, parent = priests[0]
        facts = ((f"{self.visitor}帶着{self.father}的妻子和兩個兒子到{self.place}。", arrival),
                 (f"{self.father}的妻子是{mother[1]}。", wife),
                 (f"{mother[1]}的兩個兒子中，一個名叫{a[1]}。", first),
                 (f"另一個名叫{b[1]}。", second),
                 (f"{self.other}在父親{parent}面前供祭司的職分。", priest))
        return Pair(a[1], self.other, right_unit=priest, facts=facts, sons=Sons(self.father, b[1], parent))


@dataclass(frozen=True)
class Qualified:
    left: str
    right: str
    lineage: str

    def resolve(self, verses: dict[str, str], lexicon: RoutingLexicon) -> Pair | None:
        book = next((b for b in lexicon.books if self.lineage.startswith(b.full_name)), None)
        if not book:
            return None
        family = self.lineage.removeprefix(book.full_name)
        judges = [u for u, t in verses.items() if t.endswith(f"的兒子{self.left}。")
                  and re.search("他就作了[^，。]*的士師", verses.get(_near(u, 1), ""))]
        children = [u for u, t in verses.items() if u.startswith(book.book_id + ".")
                    and kin_read.writes(self.right, t, lexicon) and "的兒子是" in t]
        if not family or len(judges) != 1 or len(children) != 1:
            return None
        judge, child = judges[0], children[0]
        intro = ids.slot_key(book.book_id, ids.parse(child).chapter, 1)
        facts = ((f"{self.left}作了士師。", _near(judge, 1)),
                 (f"{book.full_name}這一章從{family}的兒子開始記述。", intro))
        return Pair(self.left, self.right, judge, child, facts, chapter_start=(intro, family))


@dataclass(frozen=True)
class Hire:
    region: str
    employer: str
    pay: str
    origin: str
    group: str
    role: str
    relative: str

    def _matches(self, prior: list[str]) -> bool:
        if self.region and not any(f"{self.region}有一個人名叫{self.employer}" in t for t in prior):
            return False
        if self.pay and not any(f"{self.employer}說" in t and
                                "每年給你" + self.pay.replace("、", "，") + "。" in t for t in prior):
            return False
        return not self.origin or any(f"{self.origin}有一個少年人" in t and self.group + "人" in t for t in prior)

    def resolve(self, verses: dict[str, str], lexicon: RoutingLexicon) -> Pair | None:
        # Identify the youth before any supplementary graph evidence is read.
        matches = []
        appointment = f"{self.employer}分派這少年的{self.group}人作{self.role}"
        for unit, text in verses.items():
            if appointment not in text or not kin_read.writes(self.employer, text, lexicon):
                continue
            ref = ids.parse(unit)
            prior = [t for u, t in verses.items() if u.startswith(f"{ref.book_id}.{ref.chapter}.")
                     and ids.parse(u).verse < ref.verse]
            if not self._matches(prior):
                continue
            for transfer, line in verses.items():
                event = ids.parse(transfer)
                if (event.book_id != ref.book_id or event.chapter not in (ref.chapter, ref.chapter + 1)
                        or (event.chapter == ref.chapter and event.verse <= ref.verse)):
                    continue
                moved = re.match(rf"({NAME})人將{self.employer}[^，。]*和他的{self.role}都帶到", line)
                if not moved:
                    continue
                for offset in range(1, 6):
                    source = _near(transfer, offset)
                    verse = verses.get(source, "")
                    pattern = rf"的兒子({NAME})，和他的子孫作{moved[1]}支派的{self.role}"
                    for m in re.finditer(pattern, verse):
                        if kin_read.writes(m[1], verse, lexicon):
                            facts = ((f"{self.employer}分派這位{self.group}少年作{self.role}。", unit),
                                     (f"{moved[1]}人帶走了{self.employer}的{self.role}。", transfer),
                                     (f"{m[1]}和子孫作{moved[1]}支派的{self.role}，據此推定少年是{m[1]}。", source))
                            matches.append(Pair(self.relative, m[1], right_unit=source, facts=facts))
        return matches[0] if len(matches) == 1 else None


@dataclass(frozen=True)
class Genealogy:
    book: str
    subject: str
    parent: str
    other: str

    def resolve(self, verses: dict[str, str], lexicon: RoutingLexicon) -> Pair | None:
        # A son named in the genealogy may have another graph record in the
        # family list. Pin both children to the list that names their mother.
        book = _book(self.book, lexicon)
        sons = []
        for unit, text in verses.items():
            ref = ids.parse(unit)
            if ref.book_id != book:
                continue
            for m in re.finditer(rf"(?:^|[；。])({NAME})是{self.parent}的兒子[；。]", text):
                if kin_read.writes(m[1], text, lexicon):
                    sons.append((unit, m[1], ref.chapter))
        if len(sons) != 1:
            return None
        source, son, chapter = sons[0]
        start = next((u for u, t in verses.items() if u.startswith(f"{book}.{chapter}.")
                      and ids.parse(u).verse <= ids.parse(source).verse
                      and t.startswith(self.subject) and "的兒子" in t), None)
        if not start or son == self.other:
            return None
        family = (rf"{self.parent}(?:在{NAME}所生)?的兒子是([^，。；]+)。"
                  rf"這([兩二三四五六七八九十])人是(?:{NAME}的女兒)?({NAME})生的")
        matches = []
        for unit, text in verses.items():
            for m in re.finditer(family, text):
                children = re.split("[、和與]", m[1])
                count = "〇一二三四五六七八九十".index(m[2].replace("兩", "二"))
                if (len(children) == len(set(children)) == count and {son, self.other} <= set(children)
                        and m[3] != self.parent and kin_read.writes(m[3], text, lexicon)):
                    matches.append((unit, m[3]))
        if len(matches) != 1:
            return None
        unit, mother = matches[0]
        facts = ((f"{self.book}記載{self.subject}的家譜。", start),
                 (f"這份家譜記載{son}是{self.parent}的兒子。", source),
                 (f"同列的兒子中，{son}和{self.other}都是{mother}所生。", unit))
        return Pair(son, self.other, unit, unit, facts, self.parent,
                    f"{self.book}的家譜經由{son}接到{self.parent}。")


Request = Pair | Genealogy | Hire | Qualified | Visit | ListQuestion


def parse(text: str, ends: tuple[kin_people.End, ...]) -> Request | None:
    after = re.fullmatch(
        rf"在({NAME})(?:記載|所記)的({NAME})的(兒子|女兒)名單中[，,]?緊接在({NAME})之後的是誰[？?]"
        r"[他她][和與跟]\4" + RELATION, text)
    if after:
        return ListQuestion("next", after[4], parent=after[2], child_word=after[3], book=after[1])
    # Verify the captured names as whole items in a single verse list. A
    # lexicon match may straddle the boundary between a name and 都是.
    shared = re.fullmatch(
        rf"{_ONLY}({NAME})[和與跟]({NAME})都(?:是|為)({NAME})的(兒子|女兒)[，,]?(?:就)?能(?:斷定|確定|證明)"
        r"(?:他們|她們|兩人)(?:的母親是同一人|同母|是同一位母親所生)嗎[？?]?", text)
    if shared and shared[1] != shared[2]:
        return ListQuestion("mother", *shared.groups())
    if "兩個孩子" in text:
        match = re.fullmatch(
            rf"({NAME})到({NAME})見({NAME})的時候[，,]帶來了兩個孩子。這兩個孩子[和與]祭司({NAME})"
            + RELATION, text)
        if match and {match[1], match[3], match[4]} <= {e.surface for e in ends}:
            return Visit(*match.groups())
    if len(ends) == 2:
        a, b = (end.surface for end in ends)
        order = (rf"(?:家譜|經文|名單)(?:中|把|將)?{a}(?:排|列)在{b}(?:之)?前[，,]?"
                 rf"{_ONLY}(?:這個|這項|這種|此)?(?:順序|次序|排列)(?:就)?能(?:確定|斷定|證明)"
                 rf"(?:{a}是(?:{b}的)?(?:哥哥|姊姊|姐姐)|誰(?:年長|較大))[嗎呢]?[？?]?")
        if re.fullmatch(order, text):
            return ListQuestion("age", a, b)
        if re.fullmatch(re.escape(a) + r"[，,]?[和與跟、]" + re.escape(b) + RELATION, text):
            return Pair(a, b)
        match = re.fullmatch(rf"士師{a}[，,]?[和與]({NAME})家譜[裏裡]的{b}" + RELATION, text)
        if match:
            return Qualified(a, b, match[1])
    if len(ends) == 3:
        subject, parent, other = (end.surface for end in ends)
        match = re.fullmatch(
            rf"({NAME})所記{subject}的家譜[，,]?是經由{parent}的哪一個兒子往上接到{parent}[？?]"
            rf"這個兒子[和與]{other}" + RELATION + r"(?:是不是|是否)同一個母親所生[？?]?", text)
        if match:
            return Genealogy(match[1], subject, parent, other)
    if "少年人" in text:
        match = re.fullmatch(
            rf"(?:({NAME})的)?({NAME})(?:用每年([一-鿿、]{{1,40}})[，,])?請了(?:一個)?"
            rf"(?:從({NAME})來的)?({NAME})少年人作他家的({NAME})。(?:論親屬關係[，,])?"
            rf"({NAME})是這個少年人的[甚什]麼人[？?]?", text)
        if match and any(e.surface == match[7] for e in ends):
            return Hire(*match.groups(""))
    return None
