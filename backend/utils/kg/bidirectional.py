"""Read both directions of a family relationship from the retrieved verses only."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import hashlib
import re

from utils import answer_parts
from utils.kg import kin_paths
from utils.kg.kin_card import verse_ref


@dataclass(frozen=True)
class Link:
    source: str
    target: str
    kind: str
    unit: str
    context: tuple[str, ...] = ()


def _pair(question, lexicon):
    text = re.sub(r"《[^》]+》", "", question)
    if re.search(r"[？?；;].|幾|多少|分別|各自|還有|另外|何時|哪[裡裏]|為[甚什]麼|假如|如果|不是|是否", text):
        return
    if re.search(r"哪一位(?!親屬|親人)|姓名|名字|誰比|年長|年幼|哪個|哪年|還問|是誰|誰是|還需|還要|並請|分開|請列|中間|順序|請說明|解釋|何人|何處|為何", text):
        return
    # A background sentence can name other people. Bind only two explicit
    # endpoints in the final request, never an unnamed child or a group.
    text = text.rstrip("？?。").rsplit("。", 1)[-1]
    people = kin_paths._people(text, lexicon)
    if len(people) < 2:
        return
    a, b = people[-2:]
    if a.surface == b.surface:
        return
    prefix = text[:a.start]
    if len(people) > 2 and not re.search("[，,]", prefix[people[-3].end:]):
        return
    if re.search("父親|母親|兒子|女兒|祖父|祖母|妻子|丈夫|和誰|從誰|除了|以外|同名|兩位|那位", prefix):
        return
    between = text[a.end:b.start].removeprefix("氏")
    between = re.sub(r"^(太后|王后|王|太子|祭司)", "", between)
    end = text[b.end:].removeprefix("氏")
    view = r"(?:的角度來?[說看]|這邊看|那邊看|來說)[，,]"
    who = r"(?:誰|[什甚]麼人|哪一位親屬|哪一位親人|哪一種親屬|[什甚]麼親屬)"
    if re.fullmatch(view, between) and re.fullmatch(rf"(?:是|算是|算)(?:[他她]的)?{who}", end):
        return a.surface, b.surface
    action = rf"(?:{view})?(?:該|要|應|應該|會)?(?:怎麼|如何|怎樣)?"
    if re.fullmatch(action + r"(?:稱呼|叫|稱)", between) and re.fullmatch(
            r"(?:這位(?:姻親|親人|親戚)|[什甚]麼)?", end):
        return a.surface, b.surface
    if between in ("是", "成了", "算是", "算") and re.fullmatch(rf"的{who}", end):
        return b.surface, a.surface


class Family:
    """Each link has a converse. A person's sex always needs its own witness."""

    def __init__(self):
        self.links = defaultdict(set)
        self.sex = defaultdict(dict)
        self.denied = set()
        self.extra = defaultdict(set)

    def connect(self, a, b, kind, inverse, u, context=()):
        if a != b:
            self.links[a].add(Link(a, b, kind, u, context))
            self.links[b].add(Link(b, a, inverse, u, context))

    def parent(self, parent, child, unit):
        self.connect(parent, child, "child", "parent", unit)

    def marry(self, husband, wife, u):
        self.connect(husband, wife, "spouse", "spouse", u)
        self.sex[husband][True] = self.sex[wife][False] = u

    def named_role(self, a, b, role, u):
        """The text names b as a's relative. Record only the sex it entails."""
        if role in _SIBLINGS:
            male, older = _SIBLINGS[role]
            self.sex[b][male] = u
            self.connect(a, b, "older" if older else "younger", "younger" if older else "older", u)
        elif role in ("妻", "妻子", "丈夫"):
            husband, wife = (b, a) if role == "丈夫" else (a, b)
            self.marry(husband, wife, u)
        elif role in ("兒子", "女兒"):
            self.parent(a, b, u)
            self.sex[b][role == "兒子"] = u
        elif role in ("父親", "母親"):
            self.parent(b, a, u)
            self.sex[b][role == "父親"] = u
        elif role in ("祖父", "祖母"):
            self.connect(a, b, "grandparent", "grandchild", u)
            self.sex[b][role == "祖父"] = u

    def marriage_account(self, u, text, verses, lexicon):
        """Bind an omitted groom only in an uninterrupted adjacent sentence."""
        book, chapter, n = kin_paths._key(u)
        previous = f"{book}.{chapter}.{n-1}"
        lead = verses.get(previous, "")
        if not lead.endswith("，") or answer_parts._NEGATIVE.search(lead + text):
            return
        opening = kin_paths._people(lead, lexicon)
        if not opening or opening[0].start or not re.match(
                r"(?:就)?(?:曉得|知道|見|看見)他父親", lead[opening[0].end:]):
            return
        m = re.match(r"便往[^，。；]+去，(?:在他[^，。；]+之外)?又?娶了?([一-鿿‧]+?)為妻。"
                     r"她是[^。；]+的女兒，([一-鿿‧]+?)的(妹子|妹妹|姊姊)。", text)
        if not m:
            return
        names = {(p.start, p.end) for p in kin_paths._people(text, lexicon)}
        if not {m.span(1), m.span(2)} <= names:
            return
        groom, wife, sibling = opening[0].surface, m[1], m[2]
        if len({groom, wife, sibling}) != 3:
            return
        self.connect(groom, wife, "spouse", "spouse", u, (previous,))
        self.sex[groom][True] = previous
        self.extra[groom, previous].add(u)
        self.named_role(sibling, wife, m[3], u)

    def read(self, u, text, lexicon):
        for edge in kin_paths._facts(u, text, lexicon):
            if edge.relation in ("兒子", "女兒"):
                self.parent(edge.source, edge.target, u)
                self.sex[edge.target][edge.relation == "兒子"] = u
            if edge.relation == "妻子":
                self.marry(edge.source, edge.target, u)
            if edge.relation in _SIBLINGS:
                self.named_role(edge.source, edge.target, edge.relation, u)
        # Require an immediately following, singular description of one birth.
        for sentence in text.split("。"):
            previous, _, following = sentence.partition("；")
            hits = kin_paths._people(previous, lexicon)
            if len(hits) == 2 and re.match("[他她]是", following) and not answer_parts._NEGATIVE.search(previous):
                a, b = hits
                if not previous[b.end:] and re.fullmatch("又?生了?", previous[a.end:b.start]):
                    self.sex[b.surface][following[0] == "他"] = u
        for clause in re.split("[；。，]", text):
            people = kin_paths._people(clause, lexicon)
            if answer_parts._NEGATIVE.search(clause) or re.search("若|假使|倘|如果|未必|或許|難道", clause):
                if len(people) >= 2:
                    self.denied.update(p.surface for p in people)
                continue
            if len(people) == 3:
                dad, mom, child = people
                if (clause[dad.end:mom.start] == "從" and clause[mom.end:child.start] in ("氏生", "生")
                        and not clause[child.end:]):
                    self.parent(dad.surface, child.surface, u)
                    self.parent(mom.surface, child.surface, u)
                    self.sex[dad.surface][True] = self.sex[mom.surface][False] = u
            for a, b in zip(people, people[1:]):
                link, end = clause[a.end:b.start], clause[b.end:]
                if link == "是" and end.startswith("的"):
                    self.named_role(b.surface, a.surface, end[1:], u)
                if (not end or (not a.start and re.match("回|進|到|去|作|在|就|來|出|和|與|修造|說|帶|生", end))) and (
                        m := re.fullmatch("的(.{1,2}?)(?:是|名叫|叫)?", link)):
                    self.named_role(a.surface, b.surface, m[1], u)
                if (a.start == 0 and (m := re.fullmatch("王[^他她其的]{1,5}他(祖母|祖父)", link))
                        and end.startswith(("太后", "太上皇"))):
                    self.sex[a.surface][True] = u
                    self.named_role(a.surface, b.surface, m[1], u)

    def paths(self, current, target, path=()):
        for e in sorted(self.links.get(current, ()), key=lambda x: (x.target, x.kind, x.unit)):
            if any(p.source == e.target for p in path):
                continue
            if e.target == target:
                yield path + (e,)
            elif len(path) < 2:
                yield from self.paths(e.target, target, path + (e,))

    def ambiguous(self, name):
        if name in self.denied or len(self.sex[name]) > 1:
            return True
        parents = {e.target for e in self.links[name] if e.kind == "parent"}
        if len(parents) > 1:
            # Two mentions are safe to join only as one known mother and one known father.
            roles = {next(iter(self.sex[p])) for p in parents if len(self.sex[p]) == 1}
            if len(parents) != 2 or len(roles) != 2:
                return True
        return any(e.target in parents for e in self.links[name] if e.kind != "parent")

    def resolve(self, subject, target):
        for path in self.paths(subject, target):
            if any(self.ambiguous(name) for name in [subject, *(e.target for e in path)]):
                continue
            signature = tuple(e.kind for e in path)
            roles = [self.sex[e.target] for e in path]
            if any(len(r) != 1 for r in roles):
                continue
            male = tuple(next(iter(r)) for r in roles)
            labels = _DIRECT_OR_VIA_MALE.get(signature)
            if len(path) == 2 and not male[0]:
                labels = _VIA_FEMALE.get(signature)
            if len(path) == 3 and not all(male[:-1]):
                continue
            if signature in (("younger", "spouse"), ("older", "spouse")):
                labels = ("弟媳", "妹夫") if signature[0] == "younger" else ("嫂子", "姊夫")
            if labels and labels[male[-1]]:
                yield labels[male[-1]], path, [r[m] for r, m in zip(roles, male)]


_SIBLINGS = {"哥哥": (True, True), "弟弟": (True, False), "姊姊": (False, True),
             "妹妹": (False, False), "妹子": (False, False)}
_VIA_FEMALE = {
    ("spouse", "older"): ("妻姊", "妻兄"), ("spouse", "younger"): ("妻妹", "妻弟"),
    ("spouse", "parent"): ("岳母", "岳父"), ("child", "spouse"): (None, "女婿"),
    ("parent", "older"): ("阿姨", "舅舅"), ("parent", "younger"): ("阿姨", "舅舅"),
    ("older", "child"): ("外甥女", "外甥"), ("younger", "child"): ("外甥女", "外甥"),
    ("parent",)*2: ("外祖母", "外祖父"), ("child",)*2: ("外孫女", "外孫"),
}
_DIRECT_OR_VIA_MALE = {
    ("grandparent",): ("祖母", "祖父"), ("grandchild",): ("孫女", "孫子"),
    ("spouse",): ("妻子", "丈夫"),
    ("spouse", "older"): ("大姑", "大伯"), ("spouse", "younger"): ("小姑", "小叔"),
    ("spouse", "parent"): ("婆婆", "公公"), ("child", "spouse"): ("媳婦", None),
    ("older",): ("姊姊", "哥哥"), ("younger",): ("妹妹", "弟弟"),
    ("parent", "older"): ("姑姑", "伯父"), ("parent", "younger"): ("姑姑", "叔父"),
    ("older", "child"): ("姪女", "姪子"), ("younger", "child"): ("姪女", "姪子"),
    ("parent",): ("母親", "父親"), ("child",): ("女兒", "兒子"),
    ("parent",)*2: ("祖母", "祖父"), ("child",)*2: ("孫女", "孫子"),
    ("parent",)*3: ("曾祖母", "曾祖父"), ("child",)*3: ("曾孫女", "曾孫"),
}


def check(question, draft, sources, lexicon):
    trace = dict(status="skip", draft_sha=hashlib.sha256(draft.encode()).hexdigest())
    pair = _pair(question, lexicon)
    if not pair:
        return draft, trace
    subject, target = pair
    trace.update(subject=subject, target=target, status="unresolved")
    verses = answer_parts._scope(question, kin_paths.verses_for(sources, set(), None) or {})
    groups = defaultdict(dict)
    for u, text in verses.items():
        groups[kin_paths._key(u)[:2]][u] = text
    proofs = {}
    for group in groups.values():
        family = Family()
        for u, text in group.items():
            family.read(u, text, lexicon)
            if "為妻" in text:
                family.marriage_account(u, text, group, lexicon)
        for title, path, witnesses in family.resolve(subject, target):
            evidence = set(witnesses)
            for e, w in zip(path, witnesses):
                evidence.update((e.unit, *e.context))
                evidence.update(family.extra[e.target, w])
            units = sorted(evidence, key=kin_paths._key)
            key = title, tuple(e.target for e in path)
            if key not in proofs or len(units) < len(proofs[key][1]):
                proofs[key] = (path, units, witnesses)
    if len(proofs) != 1:
        return draft, trace
    (title, _), (path, units, witnesses) = next(iter(proofs.items()))

    def display(name):
        return name + "氏" if name + "氏" in question and any(name + "氏" in verses[u] for u in units) else name

    conclusion = f"{display(target)}是{display(subject)}的{title}"
    trace.update(title=title, units=units, path=[dict(vars(e), role_unit=w) for e, w in zip(path, witnesses)],
                 conclusion=conclusion, status="corrected")
    citations = [f"【{verse_ref(u)}】" for u in units]
    normalized = re.sub(r"第(\d+)章\s*(\d+)節", r"\1:\2", draft)
    expressed = conclusion in draft or (f"從{subject}" in draft and re.search(
        rf"{re.escape(target)}是[他她]的{title}", draft))
    cited = all(re.search(re.escape(verse_ref(u)) + r"(?![0-9])", normalized) for u in units)
    if expressed and cited and not answer_parts._UNSURE.search(draft):
        trace["status"] = "kept"
        return draft, trace
    return conclusion + "。" + "".join(citations), trace
