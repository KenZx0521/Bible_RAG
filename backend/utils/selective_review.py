"""Low-cost checks of explicit statements in a draft's own cited verses."""
import re

from utils.kg.kin_card import verse_ref
from utils.question_refs import read_question

_SAME = r"(?:是不是|是否為?|是)同一(?:位|個)?人嗎?$"
_PAIR = re.compile(r"(?:^|[，。；：])([一-鿿‧]{2,7})[和與跟]([一-鿿‧]{2,7}?)" + _SAME)
_BLOCK = re.compile(r"不能|不詳|無法|未(?:能|提|載|說|明|提供|指出)|沒有(?:記載|提|說|足夠)|可能|不足|不確定")
_DECIDED = re.compile(r"不是|並非|不同|兩個人|兩位|二人|同一(?:位|個)?人|相同|^是[的，。]")


def _citations(verses):
    """Match only exact, single-verse references in the permitted evidence."""
    labels = {}
    for unit in verses:
        book, ref = verse_ref(unit).split()
        if location := re.fullmatch(r"(\d+):(\d+)", ref):
            labels[book, location[1], location[2]] = unit
    if not labels:
        return
    names = "|".join(sorted({book for book, _, _ in labels}, key=len, reverse=True))
    pattern = re.compile(rf"({names})\s*第?(\d{{1,3}})\s*(?:章\s*第?(\d+)節|[:：](\d+)(?!\d))(?![-至–])")
    return labels, pattern


def _aliases(a, b):
    return (f"稱呼{a}的{b}", f"{a}（又稱{b}）", f"{a}（又名{b}）",
            f"{a}又名{b}", f"{a}又稱為{b}", f"{a}，又稱為{b}", f"{a}又稱{b}")


_ENTRIES = re.compile(r"(?:^|[，。；：])([一-鿿‧]{2,8}的(?:兒子|女兒)?)([一-鿿‧]{2,6})[和與跟]"
                      r"([一-鿿‧]{2,8}的(?:兒子|女兒)?)\2" + _SAME)


def _decision(question, draft, text):
    if re.search("不是|並非|未曾|不可|不再|不要|假如|若是|豈是|[？?]", text):
        return
    pair = _PAIR.search(question)
    if pair and pair[1] != pair[2]:
        a, b = pair.groups()
        for phrase in (*_aliases(a, b), *_aliases(b, a)):
            if re.search(re.escape(phrase) + r"(?=[、，。；和與]|$)", text) and phrase in draft:
                return f"{a}和{b}是同一人。", phrase
    entries = _ENTRIES.search(question)
    if entries and "名單" in question and entries[1] != entries[3]:
        left, name, right = entries.groups()
        listing = re.search(rf"(?:^|[，、；])({left}{name})，?[和與]({right}(?:[一-鿿‧]{{1,5}}人)?{name})(?=[、，。；]|$)", text)
        if listing and all(entry in draft for entry in listing.groups()):
            return f"名單中兩位{name}各列一項，不是同一人。", ""


def identity(questions, draft, verses):
    """Complete a comparison only when the cited wording binds both names."""
    if _BLOCK.search(draft) or _DECIDED.search(re.sub(r"是否(?:為|是)?同一(?:位|個)?人", "", draft)):
        return
    refs = _citations(verses)
    if not refs:
        return
    labels, pattern = refs
    cited = {labels.get((m[1], m[2], m[3] or m[4])) for m in pattern.finditer(draft)}
    witnesses = [(unit, claim) for unit, text in verses.items()
                 if (claim := _decision(questions[0], draft, text))]
    if len(witnesses) == 1 and witnesses[0][0] in cited:
        unit, (claim, alias) = witnesses[0]
        # A second field needs at least some new text from the same witness.
        # Leave longer lists and omissions to the full structured review.
        if len(questions) > 2 or len(questions) == 2 and not any(
                span in draft.replace(alias, "") and all(span not in q for q in questions)
                for span in re.findall(r"(?=([一-鿿]{2}))", verses[unit])
                if span not in ("稱呼", "又名", "又稱", "稱為")):
            return
        return f"{claim}【{verse_ref(unit)}】\n{draft}", unit


def can_skip(questions, draft, verses, compare):
    """Estimate review priority. A lexical match is not a proof of support."""
    if _BLOCK.search(draft) or re.search("合計|共計|加起來|總共", questions[-1]):
        return False
    if compare and not re.search(r"(?<!否)(?<!是否)是同一(?:位|個)?人|不同(?:的)?人|並非同一", draft):
        return False
    refs = _citations(verses)
    if not refs:
        return False
    labels, pattern = refs
    segments = set()
    start = 0
    for m in pattern.finditer(draft):
        unit = labels.get((m[1], m[2], m[3] or m[4]))
        if not unit:
            return False
        segment = re.sub(r"[^一-鿿]", "", draft[start:m.start()])[-80:]
        if any(segment[i:i+2] in verses[unit] for i in range(len(segment) - 1)):
            segments.add(segment)
        start = m.end()
    return len(segments) >= len(questions)


def repair_chapter(question, draft, verses):
    """Correct a one-chapter slip only for an explicitly scoped whole chapter."""
    scope = read_question(question).refs
    if len(scope) != 1 or scope[0].ch != scope[0].ch_end or scope[0].v_start is not None:
        return
    chapter = scope[0].ch
    refs = _citations(verses)
    if not refs:
        return
    labels, pattern = refs
    edits = []
    for m in pattern.finditer(draft):
        if int(m[2]) == chapter:
            continue
        unit = labels.get((m[1], str(chapter), m[3] or m[4]))
        if not unit or abs(int(m[2]) - chapter) != 1:
            return
        # Check every mention separately, never borrowing text from another line.
        before = re.split(r"[\n。！？【】]", draft[:m.start()])[-1][-50:]
        after = re.split(r"[\n。！？【】]", draft[m.end():])[0][:50]
        spans = {s for line in (before, after) for s in re.findall(r"(?=([一-鿿]{5}))", line)}
        matches = {u for u, text in verses.items() if any(s in text for s in spans)}
        if matches != {unit}:
            return
        edits.append((m.start(2), m.end(2), unit))
    if edits:
        for start, end, _ in reversed(edits):
            draft = draft[:start] + str(chapter) + draft[end:]
        return draft, list(dict.fromkeys(unit for _, _, unit in edits))
