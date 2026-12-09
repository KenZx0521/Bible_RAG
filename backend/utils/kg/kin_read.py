"""The kinship line's reading step: who a kinship question is about, when it does not write their names.

The kinship card's rule (``kin_cues``) reads a kinship word written right after a name. A question that
describes its people (那位造方舟的人，和…那個人，是什麼親屬關係) writes no such thing. For such a question the
generator's model is asked once, with the passages it will answer from: whose kinship does the question ask
about, and which verse shows who each of them is. It is told not to answer.

What it says is believed only as far as the passages bear it out. A name the question itself writes stands.
Any other must be written in a verse of the passages: the verse it cited, or the one verse holding its quote.
Written means as a person's own name, read the way the question's names are: 拿單 is not written in 約拿單, nor
雅各 in 雅各書. A person not borne out is dropped, and a question left without its people gets no card. The
verse is kept for a name the question writes too: it tells which of the people of that name is meant. Two
people are read only from a question that asks how people are related (關係, 什麼人, 親屬...): one that only
mentions a couple or a son along the way gets a card of whichever pair the passages happen to hold. One
person's relative is read only from a word that is one kinship word (外祖父, 妻子): of 母親的父親 or 妹夫 the
first word alone would walk to someone else. The word is the question's own, so of 那位王是誰的兒子 the model
says 兒子, and the one asked for is the king's parent: a word the question writes after 誰的 is walked the
other way (``_inverse``), and one asked with 誰 or 哪 in a way read as neither way is not walked at all. The
model reads; how the people are related comes from the graph (``kin_card.build_read``).

``wants`` is asked before the model is: a kinship word, or 關係, outside what the question quotes
(「稱妻子為妹子」的事件 asks about no one's wife).

Nothing here can fail a request: a provider that cannot be asked, a reply that is no JSON, a request that
times out are all a ``skip_reason``, each its own. A thought that does not end stops at ``kin_read_max_tokens``
(no JSON) or at ``kin_read_timeout_s`` (timed out), whichever the server's speed reaches first: both are the
step running out of what it was given, and neither is a provider that failed (``read_error``).
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, replace
from typing import Any, Mapping, NamedTuple, Sequence

from config import settings
from ragcommon import ids
from ragcommon.routing import RoutingLexicon
from utils.generator import build_context_blocks
from utils.kg import kin_cues, kin_people
from utils.kg.kin_cues import CHILD_FIRST, SIBLING, SPOUSE, SPOUSE_FIRST, Cue
from utils.kg.kin_people import Named
from utils.llm import get_llm_client

logger = logging.getLogger(__name__)

RELATION, RELATIVE, NONE = "relation", "relative", "none"
KINDS = (RELATION, RELATIVE, NONE)
# why a reading gave no people
UNSUPPORTED, ERROR, NO_JSON, NOT_KINSHIP, NOT_BORNE_OUT, NO_WORD, NOT_ASKED = (
    "read_unsupported", "read_error", "read_no_json", "read_not_kinship", "read_not_borne_out", "read_no_word",
    "read_relation_not_asked")
TIMED_OUT = "read_timeout"       # the model was asked and had not replied within the step's time
MIN_QUOTE = 4
MATERNAL = "外"       # 外祖父, 外孫: through a mother
# a question that asks how two people are related says so
_ASKS_RELATION = re.compile(r"關係|[什甚][麼麽]人|稱呼|親屬|親戚|血緣")
_QUOTED = re.compile(r"「[^」]*」|『[^』]*』")
# 甲是誰的兒子, 是哪一位族長的兒子, 是誰所生的小兒子: what stands right before the word when it is asked whose
# (哪一位是甲的兒子 asks which of them is). The asking stands right after the word that says the person is that
# relative (是, 作了, 成為, 稱為): 娶了誰的女兒 and 他哪一個妻子所生的兒子 say whose, and not that the person is one.
# 娶的是誰的女兒 and 最疼愛的是哪一個妻子所生的兒子 say who the one married or loved is: 是 right after 的 is not read.
# One phrase stands between the asking and the word: no blank, no new line, no 、 ： …
_IS_ONE = r"(?:(?<=[是乃係作做])(?<!的是)|(?<=[作做成當]了)|(?<=成為)|(?<=稱為)|(?<=屬於))"
_OF_WHOM = re.compile(_IS_ONE + r"(?:誰|何人|[什甚][麼麽]人|哪一?[位個][^，。；！？,;!?\s、：:…的是為]{0,6})(?:所生)?[的之]"
                      r"[^，。；！？,;!?\s、：:…的]{0,2}\Z")
# 是誰兒子: the 的 left out. A 的 right before the 是 is kept: 娶的是誰女兒 is not read either
_OF_WHOM_BARE = re.compile(r"(的)?是(?:誰|何人|[什甚][麼麽]人)\Z")
# the asking seen, and not read as whose: 是誰最小的兒子, 是哪些人的父親, 是哪一位作過士師的人的兒子
_CLAUSE_SO_FAR = re.compile(r"[^，。；！？,;!?]*$")
_ASKER = re.compile(r"誰|何人|[什甚][麼麽]人|哪(?![裏裡兒])")       # 哪裏 asks about no one
_ASKER_IS = re.compile(r"[^的之是為]{0,8}是")                  # 誰是甲的第三個兒子: which of them is
_OF = re.compile(r"[的之]")
_IS = re.compile(r"[是為]")
# where the word is asked for with no 誰 before it, its clause or what follows says so: 有幾個兒子, 他的兒子又是誰,
# 兒子叫什麼名字, 兒子當中，誰…. What follows asks for the word only when the asking is the word's own: nothing but
# 們, 當中 (最小的), a comma, 又 / 一共 and 是 / 有 / 叫 stands between them. 與他和他的兒子立了什麼約 only mentions the word, and so
# do 他的兒子們往哪個地方去了 and 把長子的名分賣給了誰, whose asking belongs to another verb
_HOW_MANY = re.compile(r"幾[個位人名]|多少")
_ALSO = r"(?:[又也還都共]|各自?|到底|究竟|分別|一共|總共)*"
_ASKED_AFTER = re.compile(
    r"們?(?:的名字" + _ALSO + r"(?:是|叫)?[什甚][麼麽]"
    r"|(?:(?:當中|之中|中間|裏面|裡面|中)(?:最[^，。；！？,;!?的]{1,3}的)?)?[，,]?" + _ALSO +
    r"(?:(?:是|有|為)?(?:誰|何人|[什甚][麼麽]人|哪(?![裏裡兒])|幾[個位人名]|多少[個位人名])|名?叫[做作]?[什甚][麼麽]))")
# 是誰的兒子？ 是誰兒子呢， 是誰的兒子之一: the word closes what is said of the person. 是誰的兒子接續他作王, 是誰的兒子的妻子,
# 是誰父親是誰 and 是誰兒子又是誰的孫子 go on after it
_CLOSES = re.compile(r"(?:之一)?[呢啊呀嗎]?(?!\w)")
_OTHER_IN_LAW = {SPOUSE_FIRST: CHILD_FIRST, CHILD_FIRST: SPOUSE_FIRST}
# what may follow the kinship word in a word that is still one relative: 祖+父, 妻+子, 哥+哥, 媳+婦, not 妹+夫
_REST_OF_WORD = re.compile(r"(?:(?<=媳)婦)?[親子父母弟兄妹姊姐哥們女兒叔伯舅姑姨侄甥孫祖裔代婆公輩長]*")
_OF_THE_SPOUSE = "子們"                          # 妻+子; 妻+舅 and 妻+兒 are other people
_OF_A_SIBLING = "兄弟姊姐妹哥們長"                # 兄+弟, 姊+妹, 兄+長; 兄+子 is his son
_A_SISTER = "妹子"
_TO_THE_SIDE = frozenset("弟兄妹姊姐哥叔伯舅姑姨侄甥")    # 母+舅, 父+兄: not the parent the first word walks to
_ONE_OF_SEVERAL = frozenset("小大長次幼眾")              # 小+兒子, 長+兄, 眾+弟兄: still a child, still a sibling
# the translation's own words that the rules' table does not hold; only the reading step reads them
_MORE_WORDS: tuple[tuple[str, Cue], ...] = (
    ("外甥", Cue(near=True)), ("姪", Cue(near=True)), ("兒婦", Cue(near=True, in_law=CHILD_FIRST)))

# ``people`` last: a model that has written an empty list has nothing left to write
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": list(KINDS)},
        "relative_word": {"type": "string"},
        "people": {"type": "array", "maxItems": 2, "items": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "in_question": {"type": "boolean"},
                           "passage": {"type": "integer"}, "verse": {"type": "integer"},
                           "quote": {"type": "string"}},
            "required": ["name", "in_question", "passage", "verse", "quote"]}},
    },
    "required": ["kind", "relative_word", "people"],
}

SYSTEM = ("你是聖經問答系統裡的一個小工具，只做一件事：讀問題與經文段落，認出問題問的是哪些人之間的親屬關係。"
          "你不回答問題，只輸出 JSON。")
ASK = """以下是經文段落：

{context}

---

問題：{question}

你的工作不是回答這個問題，也不用找出答案。只要認出：這個問題最後問的親屬關係，是關於哪些人。

- kind 填 relation：問題最後問的是「兩個人之間是什麼親屬關係」。people 列出這兩個人。
- kind 填 relative：問題最後問的是「某一個人的某位親屬是誰」。people 只列這一個人（被問到親屬的那個人，不是答案），relative_word 填問題裡的親屬詞（例如 外祖父、妻子、兒子）。答案在不在經文段落裡都沒有關係。
- kind 填 none：問題最後問的不是親屬關係；或者要列的人在經文段落裡找不到名字。people 留空。

怎麼認人：
- 問題直接寫出名字的，就用那個名字。
- 問題用描述的（例如「那位造方舟的人」），從經文段落裡找出這個人的名字。
- 要列的是關係兩端最後的那個人。例如「甲的祖母和乙是什麼關係」，要列的是甲的祖母本人（從經文段落找出她的名字）和乙，不是甲。
- 用描述指的人，經文段落要寫出符合整個描述的那個人才算找到。段落裡只符合一部分的人不算（例如描述是「娶了某人女兒的那位王」，段落裡只是剛好有一位王）。
- 經文段落裡找不到名字的人不要猜，也不可以用經文段落以外的知識補；這種情況 kind 填 none。

people 的每一個人要填：
- name：只填名字本身（例如 挪亞），不加描述、稱號或「某某的兒子」
- in_question：這個名字是不是問題裡直接寫出來的
- passage：段落編號（方括號裡的數字）
- verse：節號；這一節必須寫著這個名字，而且看得出就是問題所指的那個人
- quote：這一節裡含有這個名字的一小段原文
同名的人很多，所以問題直接寫出名字的人也要填 passage、verse、quote，指出經文段落裡哪一節說的就是問題所指的這一位；經文段落裡真的沒有提到他，才填 0、0、空字串。"""

_VERSE = re.compile(r"\*\*([1-9][0-9]*)(?:-([1-9][0-9]*))?\*\* ")
_SPACE = re.compile(r"\s+")


@dataclass(frozen=True)
class Reading:
    """Whom the question asks about, as far as the passages bear the model out."""

    kind: str = NONE
    people: tuple[Named, ...] = ()
    cue: Cue | None = None             # relative: the direction its kinship word asks for
    maternal: bool = False             # relative: the word says through a mother (外祖父)
    dropped: tuple[str, ...] = ()      # the names not borne out
    ms: float = 0.0
    skip_reason: str | None = None

    @property
    def found(self) -> bool:
        return self.skip_reason is None and bool(self.people)


class Verse(NamedTuple):
    unit: str
    first: int
    last: int
    text: str


def wants(question: str, lexicon: RoutingLexicon) -> bool:
    """A kinship word, or 關係, in the question once its names, its books and what it quotes are blanked
    out: no model."""
    masked = kin_cues.masked(question, kin_people.names_read(question, lexicon), lexicon)
    masked = _QUOTED.sub(lambda quoted: kin_cues.MASK * len(quoted.group()), masked)
    return (kin_cues.RELATION in masked or any(word in masked for word, _ in _MORE_WORDS)
            or any(kin_cues.word_at(masked, i) is not None for i in range(len(masked))))


def messages(question: str, results: Sequence[Mapping[str, Any]]) -> list[dict]:
    """The reading prompt over the context blocks the generator will read, numbered the same."""
    context = "\n\n".join(build_context_blocks(list(results)))
    return [{"role": "system", "content": SYSTEM},
            {"role": "user", "content": ASK.format(context=context, question=question)}]


def parse(text: str) -> dict[str, Any] | None:
    """The model's reply as the schema's object; None when it is not one."""
    try:
        doc = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(doc, dict) or doc.get("kind") not in KINDS or not isinstance(doc.get("people"), list):
        return None
    return doc


def verses_of(result: Mapping[str, Any]) -> list[Verse]:
    """The verses of a result's content, in order. The unit keys are the result's own when it lists one per
    verse; else they are counted from its start key, a verse number that falls back meaning the next chapter."""
    content = result.get("content") or ""
    marks = list(_VERSE.finditer(content))
    refs = [ref.get("unit_key") for ref in result.get("unit_refs") or ()]
    listed = refs if len(refs) == len(marks) and all(refs) else None
    start = ids.parse(result["start_key"]) if not listed and result.get("start_key") else None
    chapter, previous, out = (start.chapter if start else None), 0, []
    for k, mark in enumerate(marks):
        first, last = int(mark.group(1)), int(mark.group(2) or mark.group(1))
        text = content[mark.end():marks[k + 1].start() if k + 1 < len(marks) else len(content)].strip()
        if listed:
            unit = listed[k]
        elif start is None:
            continue
        else:
            chapter += first < previous
            unit = f"{start.book_id}.{chapter}.{first}" + (f"-{last}" if last != first else "")
        previous = first
        out.append(Verse(unit, first, last, text))
    return out


def _squeezed(text: str) -> str:
    return _SPACE.sub("", text)


def _written(name: str, text: str, lexicon: RoutingLexicon, read: bool = False) -> bool:
    """Whether the text writes the name as a person's: under this spelling or another the lexicon holds for
    the same name (流便 for 呂便, 西門彼得 for 西門‧彼得), and not inside another name (拿單 in 約拿單), in a
    book's name, or as a people's (以色列人, 猶大王希西家). Two names the lexicon holds apart are not one
    here (亞伯蘭 does not write 亞伯拉罕, nor 西門‧彼得 彼得): the model is to say the name the verse writes.
    Kinship words are masked first, as the question's are: 你哥哥亞倫 reads 亞倫, not the place 哥亞.
    ``read``: only where the lexicon reads the name; one it does not read is not looked for."""
    text = kin_people.without_kin_words(lexicon.mask_books(text))
    hits = lexicon.match(text)
    same = set(kin_people.end_of_name(name, lexicon).lookups)
    if any(same & {hit.surface, *(t.label for t in hit.targets)} and kin_people.is_person(text, hit, hits)
           for hit in hits):
        return True
    if read:
        return False
    at = text.find(name)           # a name the lexicon does not read
    while at >= 0:
        end = at + len(name)
        if not any(hit.start < end and at < hit.end for hit in hits) and not kin_people.reads_as_a_people(text, end):
            return True
        at = text.find(name, at + 1)
    return False


def writes(name: str, text: str, lexicon: RoutingLexicon) -> bool:
    """Whether a verse writes the name as a person, where the lexicon reads it: the card asks it of the kin
    of a record, whose names nobody gave for this verse. A name the lexicon does not read is not searched
    for as the model's is: 但, a son of 雅各, is the first word of thousands of verses."""
    return _written(name, text, lexicon, read=True)


def _verse_of(person: Mapping[str, Any], name: str, results: Sequence[Mapping[str, Any]],
              lexicon: RoutingLexicon) -> str | None:
    """The verse that bears a person out: the cited one if it writes the name, else the one verse holding
    the quote (a quote that writes the name and is long enough to be found once)."""
    index, verse = person.get("passage"), person.get("verse")
    if isinstance(index, int) and not isinstance(index, bool) and 1 <= index <= len(results) and isinstance(verse, int):
        cited = [v for v in verses_of(results[index - 1])
                 if v.first <= verse <= v.last and _written(name, v.text, lexicon)]
        if cited:
            return cited[0].unit
    quote = _squeezed(str(person.get("quote") or ""))
    if len(quote) < MIN_QUOTE or not _written(name, quote, lexicon):
        return None
    holding = {v.unit for result in results for v in verses_of(result) if quote in _squeezed(v.text)}
    return holding.pop() if len(holding) == 1 else None


def _first_word(word: str) -> tuple[Cue, int] | None:
    """The cue of the kinship word that ``word`` starts with, and its length."""
    more = next(((cue, len(w)) for w, cue in _MORE_WORDS if word.startswith(w)), None)
    if more is not None:
        return more
    cue = kin_cues.word_at(word, 0)
    return None if cue is None else (cue, kin_cues.word_length(word, 0))


def _cue_of(word: str) -> Cue | None:
    """The cue of a word that is one kinship word and nothing more: not 妹夫, 母舅 or 妻兄, where the first
    word alone walks to someone else. 小兒子, 長兄 and 眾弟兄 are the child and the sibling they end in (the
    card lists them all and leaves which to the passages); 小叔 and 大伯 are not read."""
    word = word.strip()
    if _first_word(word) is None and word[:1] in _ONE_OF_SEVERAL:
        cue = _one_word(word[1:])
        plain = cue is not None and not cue.near and not cue.in_law and bool(cue.down or cue.side == (SIBLING,))
        return cue if plain else None
    return _one_word(word)


def _one_word(word: str) -> Cue | None:
    first = _first_word(word)
    if first is None or not _REST_OF_WORD.fullmatch(word, first[1]):
        return None
    cue, rest = first[0], word[first[1]:]
    if SPOUSE in cue.side and rest.strip(_OF_THE_SPOUSE):
        return None
    if SIBLING in cue.side and rest.strip(_OF_A_SIBLING) and word != _A_SISTER:
        return None
    if (cue.up or cue.down or cue.in_law) and _TO_THE_SIDE & set(rest):
        return None
    return cue


def _inverse(cue: Cue) -> Cue:
    """The cue from the other end: whose 兒子 someone is is a parent, whose 岳父 a child's spouse. A sibling,
    a spouse and the near kin are the same from either end."""
    return replace(cue, up=cue.down, down=cue.up, in_law=_OTHER_IN_LAW.get(cue.in_law, ""))


_MENTIONED = object()       # the word stands there and nothing asks who


def _asked_at(cue: Cue, question: str, place: re.Match) -> Cue | object | None:
    """How the word is asked where it stands at ``place``: its cue, the cue turned around, None when it is
    asked in a way read as neither, ``_MENTIONED`` when nothing there asks who."""
    before = question[:place.start()]
    if _OF_WHOM.search(before):        # 是誰的兒子接續他作王, 是誰的兒子的妻子: not said to be that relative
        return _inverse(cue) if _CLOSES.match(question, _REST_OF_WORD.match(question, place.end()).end()) else None
    bare = _OF_WHOM_BARE.search(before)
    if bare:    # 是誰兒子？ is whose. With neither 的 nor a mark, what goes on does not tell who from whose: 是誰父親是誰
        # asks who he is and then for the father, 是誰兒子又是誰的孫子 whose son he is
        closes = _CLOSES.match(question, _REST_OF_WORD.match(question, place.end()).end())
        return _inverse(cue) if closes and not bare.group(1) else None
    clause = _CLAUSE_SO_FAR.search(before).group()
    asker = _ASKER.search(clause)
    if asker is None:                  # 他的兒子是誰, 有幾個兒子; 與他和他的兒子立了什麼約 asks about no son
        return cue if _HOW_MANY.search(clause) or _ASKED_AFTER.match(question, place.end()) else _MENTIONED
    if not _OF.search(clause, asker.end()):
        return cue                     # 有哪些兒子, 大衛的哪一個兒子
    if not _IS.search(clause[:asker.start()]) and _ASKER_IS.match(clause, asker.end()):
        return cue                     # 誰是甲的第三個兒子
    return None


def _asked_for(word: str, question: str) -> Cue | None:
    """The cue of the relative the question asks for: the word's, turned around when the question asks
    whose such relative the person is. The word's last place in the question is where it asks last. Asked
    with 誰 or 哪 in a way that is read as neither (是誰最小的兒子, 是哪些人的父親), it is no cue: a card walked
    the wrong way answers the opposite question. So is a word asked whose at one place and only mentioned at
    its last (是誰的兒子？上帝與他和他的兒子立了什麼約？): which of the two the model meant is not told."""
    cue = _cue_of(word)
    if cue is None or _inverse(cue) == cue:
        return cue
    word = word.strip()
    if word not in question and _first_word(word) is None:
        word = word[1:]                # 小兒子 of a question that writes 最小的兒子: asked where 兒子 stands
    places = list(re.finditer(re.escape(word), question))
    if not places:
        return cue
    last = _asked_at(cue, question, places[-1])
    if last is not _MENTIONED:
        return last
    earlier = [_asked_at(cue, question, place) for place in places[:-1]]
    return cue if all(how is _MENTIONED or how == cue for how in earlier) else None


def _names(doc: Mapping[str, Any]) -> list[str]:
    return [str(person.get("name") or "").strip() for person in doc["people"] if isinstance(person, Mapping)]


def borne_out(doc: Mapping[str, Any], question: str, results: Sequence[Mapping[str, Any]],
              lexicon: RoutingLexicon) -> Reading:
    """The reading the passages bear out: its people each with a verse (or written in the question)."""
    if doc["kind"] == NONE:
        return Reading(skip_reason=NOT_KINSHIP)
    if doc["kind"] == RELATION and not _ASKS_RELATION.search(question):
        return Reading(skip_reason=NOT_ASKED)
    wanted = 2 if doc["kind"] == RELATION else 1
    listed = [name for name in dict.fromkeys(_names(doc)) if name]
    asked = kin_people.read_question(question, lexicon)
    kept: list[Named] = []
    dropped: list[str] = []
    for person in doc["people"]:
        name = str(person.get("name") or "").strip() if isinstance(person, Mapping) else ""
        if not name:
            continue
        unit = _verse_of(person, name, results, lexicon)
        if unit is None and kin_people.written(asked, kin_people.end_of_name(name, lexicon)) is None:
            dropped.append(name)
        else:
            kept.append(Named(name, unit))
    people = tuple(dict.fromkeys(kept))
    # everyone the model listed must stand: one of two dropped is no reading of the one left
    if len(listed) != wanted or len(people) != wanted or len({p.surface for p in people}) != wanted:
        return Reading(dropped=tuple(dropped), skip_reason=NOT_BORNE_OUT)
    if doc["kind"] == RELATION:
        return Reading(RELATION, people, dropped=tuple(dropped))
    word = str(doc.get("relative_word") or "")
    cue = _asked_for(word, question)
    if cue is None:
        return Reading(dropped=tuple(dropped), skip_reason=NO_WORD)
    maternal = MATERNAL in word and bool(cue.up or cue.down)       # 外祖父, 外孫; not 外甥
    return Reading(RELATIVE, people, cue, maternal, tuple(dropped))


async def read(question: str, results: Sequence[Mapping[str, Any]], lexicon: RoutingLexicon) -> Reading:
    """Ask the model whom the question's kinship is about, and keep what the passages bear out. Never raises."""
    started = time.perf_counter()
    try:
        text = await get_llm_client().chat_json(
            messages(question, results), SCHEMA, max_tokens=settings.kin_read_max_tokens,
            thinking=settings.kin_read_thinking, timeout=settings.kin_read_timeout_s)
        doc = parse(text)
        reading = Reading(skip_reason=NO_JSON) if doc is None else borne_out(doc, question, results, lexicon)
    except NotImplementedError:
        reading = Reading(skip_reason=UNSUPPORTED)
    except TimeoutError as exc:
        logger.warning("kin_read timed out: %r", exc)
        reading = Reading(skip_reason=TIMED_OUT)
    except Exception as exc:  # noqa: BLE001 — the question goes on without the card
        logger.warning("kin_read failed: %r", exc)
        reading = Reading(skip_reason=ERROR)
    return Reading(reading.kind, reading.people, reading.cue, reading.maternal, reading.dropped,
                   round((time.perf_counter() - started) * 1000, 2), reading.skip_reason)
