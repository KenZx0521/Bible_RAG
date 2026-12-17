"""Compile small episode graphs from the pinned text and kinship layer.

An edge runs from a person to that person's relative. A role or a namesake
is local to a passage. These edges are never inserted into the global graph.
"""
from collections import defaultdict
from dataclasses import dataclass
import re

from family import ordered


@dataclass(frozen=True)
class Link:
    src: str
    dst: str
    role: str
    units: tuple[str, ...]


@dataclass(frozen=True)
class Episode:
    kind: str
    actor: str
    scene: tuple[str, ...]        # must overlap the retrieved text, not just the graph
    evidence: tuple[str, ...]     # supports the narrative identification
    edges: tuple[Link, ...]
    identification: str
    context: str = ""             # relevant title, household or occupation


def single(values):
    values = set(values)
    return next(iter(values)) if len(values) == 1 else None


class Episodes:
    def __init__(self, graph, rulers):
        self.g = graph
        self.labels = {}
        self.chapters = defaultdict(list)
        for v in graph.corpus.verses:
            self.chapters[v.book_id, v.chapter].append(v)
        self.kings = defaultdict(set)
        for record in rulers["nodes"]:
            p = graph.rulers.get(record["id"])
            kingdom = {"I": "以色列王", "J": "猶大王"}.get(record["kingdom"])
            if p and kingdom and not record["pending"]:
                self.kings[kingdom, graph.name(p)].add(p)
        self.items = list(self.compile())

    def name(self, p):
        return self.labels[p] if p in self.labels else self.g.name(p)

    def local(self, v, label):
        p = f"role/{v.unit_key}/{label}"
        self.labels[p] = label
        return p

    def at(self, v, name):
        return self.g.held(v, name)

    def adjacent(self, p, direction, unit=None):
        return [(b, e) for d, b, e in self.g.adj.get(p, ())
                if d == direction and (unit is None or unit in e.units)]

    def parent(self, child, parent, tag, unit):
        if (not child or not parent or child == parent or
                self.g.sex.get(parent) == {"F": "女", "M": "男"}[tag]):
            return None
        if any(b == parent for b, _ in self.adjacent(child, "U", unit)):
            return Link(child, parent, tag, (unit,))

    def compile(self):
        for (book, number), chapter in self.chapters.items():
            previous = self.chapters.get((book, number - 1), [])
            later = self.chapters.get((book, number + 1), [])
            for i, v in enumerate(chapter):
                if not v.tokens:
                    continue
                if "妻子起名叫" in v.text:
                    yield from self.named_wife(v, previous, chapter[:i], later)
                if "分派" in v.text and "作祭司" in v.text:
                    yield from self.appointment(v, chapter[:i], later)
                if "你母親" in v.text and i:
                    yield from self.dialogue(v, chapter[i-1], chapter[i+1:])
                if "他女兒" in v.text:
                    yield from self.daughter(v, chapter[:i])
                if "所生的孩子" in v.text:
                    yield from self.earlier_child(v, previous, chapter[i+1:i+14])
                if "兩個兒子的母親" in v.text and i:
                    yield from self.mother_of_pair(v, chapter[i-1])
                if re.search("生了(?:一個)?兒子，.{0,8}(?:起名叫|名叫)", v.text):
                    yield from self.birth(v)

    def named_wife(self, v, previous, earlier, later):
        if len(v.tokens) != 2 or v.gap(0, 1) not in ("給他妻子起名叫", "給妻子起名叫"):
            return
        man, woman = (t.norm_key for t in v.tokens)
        husband, mother = self.at(v, man), self.at(v, woman)
        if not husband or not mother or self.g.sex.get(mother) != "女":
            return
        named = [r for r in later if "妻子" + woman in r.text and self.at(r, woman) == mother]
        if len(named) != 1:
            return
        birth = named[0]
        edges = []
        for son, _ in self.adjacent(mother, "D", birth.unit_key):
            edge = self.parent(son, mother, "M", birth.unit_key)
            if not edge:
                continue
            edges.append(edge)
            # A husband, a birth, and the next generation in adjacent verses.
            # Keep the newborn separate even if its global ID contains two lineages.
            for a, b in zip(later, later[1:]):
                if len(a.tokens) < 2 or a.tokens[0].norm_key != self.name(son) or self.at(a, self.name(son)) != son:
                    continue
                if not re.fullmatch("與妻子同房，他妻子就懷孕，生了", a.gap(0, 1)):
                    continue
                child = a.tokens[1].norm_key
                base = self.at(a, child)
                if (not base or "他兒子的名" not in a.text or len(b.tokens) < 2 or b.gap(0, 1) != "生"
                        or b.tokens[0].norm_key != child or self.at(b, child) != base):
                    continue
                next_child = self.at(b, b.tokens[1].norm_key)
                if self.parent(next_child, base, "F", b.unit_key):
                    scoped = self.local(a, child)
                    edges.extend([Link(scoped, son, "F", (a.unit_key,)),
                                  Link(next_child, scoped, "F", (a.unit_key, b.unit_key))])
        for a, b in zip(later, later[1:]):
            if (len(a.tokens) < 2 or self.at(a, man) != husband or a.tokens[0].norm_key != man or
                    not re.fullmatch("又?與妻子同房，她就生了一個兒子，起名叫", a.gap(0, 1))):
                continue
            son = self.at(a, a.tokens[1].norm_key)
            if not self.parent(son, husband, "F", a.unit_key):
                continue
            if any(self.g.sex.get(p) == "女" and p != mother for p in self.g.parents(son)):
                continue
            edges.append(Link(son, mother, "M", (v.unit_key, birth.unit_key, a.unit_key)))
            for child, _ in self.adjacent(son, "D", b.unit_key):
                link = self.parent(child, son, "F", b.unit_key)
                if link and self.g.sex.get(son) == "男":
                    edges.append(link)
        if not edges:
            return
        note = f"依夫妻稱呼與後文命名，推定這位女人是{man}的妻子{woman}。"
        # The household, not every woman mentioned in these chapters.
        scene = tuple(r.unit_key for r in earlier if "女人" in r.text and
                      ("她丈夫" in r.text or "引誘" in r.text))
        couple = single(r.unit_key for r in earlier if "那人和他妻子" in r.text)
        if scene and couple:
            yield Episode("wife", mother, scene, (couple, v.unit_key, birth.unit_key), tuple(edges), note)
        creation = single(r.unit_key for r in previous if "造成一個女人" in r.text)
        marriage = single(r.unit_key for r in previous if "夫妻二人" in r.text)
        identity = single(r.unit_key for r in previous if "名叫" + man in r.text and self.at(r, man) == husband)
        if creation and marriage and identity:
            yield Episode("wife", mother, (creation,), (identity, marriage, v.unit_key, birth.unit_key),
                          tuple(edges), note)

    def appointment(self, v, earlier, later):
        if len(v.tokens) < 2 or not v.gap(0, 1).startswith("分派這少年"):
            return
        host, group = (x.norm_key for x in v.tokens[:2])
        if group + "人作祭司" not in v.text:
            return
        origin = single(r.unit_key for r in earlier if "一個少年人" in r.text and group + "人" in r.text)
        offer = single(r.unit_key for r in earlier if host in r.text and "為祭司" in r.text and "每年" in r.text)
        if not origin or not offer:
            return
        # Transfer of an office needs both the old household and the new group.
        for i, transfer in enumerate(later):
            if (not transfer.tokens or host not in transfer.text or "他的祭司" not in transfer.text
                    or "帶到" not in transfer.text):
                continue
            tribe = transfer.tokens[0].norm_key
            bridge = [r.unit_key for r in later[:i] if "祭司" in r.text and "支派" in r.text]
            matches = [r for r in later[i+1:i+6] if tribe + "支派的祭司" in r.text]
            if len(bridge) != 1 or len(matches) != 1:
                continue
            w = matches[0]
            for j in range(len(w.tokens)-2):
                if w.gap(j, j+1) != "的孫子、" or w.gap(j+1, j+2) != "的兒子":
                    continue
                grand, father, son = (self.at(w, x.norm_key) for x in w.tokens[j:j+3])
                path = [self.parent(son, father, "F", w.unit_key), self.parent(father, grand, "F", w.unit_key)]
                if not all(path):
                    continue
                for sibling, relation in self.adjacent(grand, "B"):
                    elder = [u for u in relation.units if re.search("哥哥.{0,6}" + re.escape(self.name(sibling)),
                             self.g.verses[u]) and self.name(grand) in self.g.verses[u]]
                    if elder:
                        path.append(Link(grand, sibling, "E", (elder[0],)))
                note = (f"依{host}家祭司被帶走和{tribe}支派後續任職的記載，"
                        f"推定那位{group}少年是{self.name(son)}。這是跨章辨識。")
                yield Episode("office", son, (origin, offer, v.unit_key),
                              (*bridge, transfer.unit_key, w.unit_key), tuple(path), note, host)

    def dialogue(self, v, previous, later):
        # A speaks to B, then B answers "your mother X". Resolve A's title
        # from the preceding line and the accession record, not an unscoped name.
        if len(v.tokens) < 4 or v.gap(0, 1) != "見":
            return
        child, speaker = (x.norm_key for x in v.tokens[:2])
        if speaker + "說：「你母親" not in v.text or child == speaker:
            return
        title = single(t for t in ("以色列王", "猶大王") if t + child in previous.text)
        if not title or speaker not in previous.text:
            return
        p = single(self.kings[title, child])
        mother = single(x.norm_key for x in v.tokens if v.text[:x.start].endswith("你母親"))
        if not p or not mother:
            return
        m = single(self.g.by_name.get(mother, ()))
        if not m or self.g.sex.get(m) != "女" or self.g.people[m]["kin_conflict"]:
            return
        if any(self.g.sex.get(b) == "女" and b != m for b in self.g.parents(p)):
            return
        speech = Link(p, m, "M", (previous.unit_key, v.unit_key))
        ancestors = []
        for f, edge in self.adjacent(m, "U"):
            for u in edge.units:
                if "王" + self.name(f) + "的女兒" + mother in self.g.verses[u] and self.g.sex.get(f) != "女":
                    ancestors.append(Link(m, f, "F", (u,)))
        for i, w in enumerate(later):
            if speaker not in w.text or mother not in w.text or "窗戶" not in w.text:
                continue
            scene = [r.unit_key for r in later[i:i+6] if re.search("窗戶|扔下來|葬埋", r.text)]
            witness = [r.unit_key for r in later[i+1:i+8] if mother + "的屍首" in r.text]
            if len(scene) >= 3 and len(witness) == 1:
                note = f"依{speaker}到場和後文對屍首的記載，這位婦人是{mother}。對話的對象是{title}{child}。"
                yield Episode("dialogue", m, tuple(scene), tuple(witness), (speech, *ancestors), note, title)

    def daughter(self, v, earlier):
        if "他女兒" not in v.text or "獨生" not in v.text:
            return
        parent = v.tokens[0].norm_key
        p = self.at(v, parent)
        if not p or self.g.sex.get(p) == "女":
            return
        for x, y, z in zip(earlier, earlier[1:], earlier[2:]):
            if (self.at(x, parent) != p or self.at(y, parent) != p or self.at(z, parent) != p
                    or "他的弟兄" not in z.text or parent + "是" not in x.text
                    or "妻所生的兒子" not in y.text or "趕逐" + parent not in y.text):
                continue
            grand = single(a for a, _ in self.adjacent(p, "U", x.unit_key)
                           if self.name(a) + "的妻" in y.text and self.at(y, self.name(a)) == a)
            if not grand or "妓女的兒子" not in x.text or "妓女的兒子" not in y.text:
                continue
            child = self.local(v, parent + "的獨生女兒")
            brothers = self.local(y, "趕走" + parent + "的那群人")
            proof = (x.unit_key, y.unit_key, z.unit_key)
            edges = (Link(child, p, "F", (v.unit_key,)), Link(p, brothers, "H", proof))
            yield Episode("daughter", child, (v.unit_key, y.unit_key), proof, edges,
                          f"迎接{parent}的是他的獨生女兒。{parent}和趕走他的人都是{self.name(grand)}的兒子。")

    def earlier_child(self, v, previous, later):
        for i in range(len(v.tokens)-1):
            if v.gap(i, i+1) not in ("妻給", "的妻給") or not v.after(i+1).startswith("所生的孩子"):
                continue
            former, father = (x.norm_key for x in v.tokens[i:i+2])
            spouse, p = self.at(v, former), self.at(v, father)
            if not p or not spouse or self.g.sex.get(p) != "男":
                continue
            partners = [(w, r.unit_key) for w, e in self.adjacent(spouse, "S") for r in previous
                        if r.unit_key in e.units and former + "的妻" + self.name(w) in r.text]
            if len(partners) != 1:
                continue
            m, marriage = partners[0]
            first = single(r.unit_key for r in previous if "給" + father + "生了一個兒子" in r.text
                           and self.at(r, father) == p)
            died = single(r.unit_key for r in later if re.search("到第.日，孩子死了", r.text))
            care = single(r.unit_key for r in later if father in r.text and "禁食" in r.text and "這孩子" in r.text)
            if not (first and died and care):
                continue
            for r in later:
                if self.g.corpus.position[r.unit_key] <= self.g.corpus.position[died]:
                    continue
                if (father + "安慰他的妻" + self.name(m) not in r.text or "生了兒子" not in r.text
                        or self.at(r, father) != p or self.at(r, self.name(m)) != m):
                    continue
                for son, _ in self.adjacent(m, "D", r.unit_key):
                    if "起名叫" + self.name(son) not in r.text:
                        continue
                    father_witness = next((u for b, e in self.adjacent(son, "U") if b == p for u in e.units
                                           if father + "的兒子" + self.name(son) in self.g.verses[u]), None)
                    if not father_witness:
                        continue
                    older = self.local(v, "先出生而夭折的孩子")
                    evidence = (marriage, first, v.unit_key, died, r.unit_key, father_witness)
                    note = (f"{former}的妻子是{self.name(m)}。從先前的生子記載與孩子死後的另一次生育，"
                            f"推定兩個男孩的父母都是{father}和{self.name(m)}。")
                    yield Episode("earlier_child", older, (v.unit_key, care, died), evidence,
                                  (Link(son, older, "O", evidence),), note, father)

    def mother_of_pair(self, v, previous):
        for token in v.tokens:
            if not v.text[token.end:].startswith("兩個兒子的母親"):
                continue
            father = self.at(v, token.norm_key)
            children = [b for b, _ in self.adjacent(father, "D") if self.g.sex.get(b) == "男"]
            if len(children) != 2 or not self.g.siblings(children[0]).get(children[1]):
                continue
            units = [u for u in self.g.people[father]["mention_units"]
                     if all(self.name(p) in self.g.verses[u] for p in children)
                     and "使徒" in self.g.verses[u] and token.norm_key + "的兒子" in self.g.verses[u]]
            if not units:
                continue
            mother = self.local(v, token.norm_key + "兩個兒子的母親")
            edges = tuple(Link(b, mother, "M", (v.unit_key, units[0])) for b in children)
            note = f"{token.norm_key}的兩個兒子是{'和'.join(map(self.name, children))}。這段經文以母親的身分稱呼她，沒有寫出她的名字。"
            yield Episode("mother", mother, (previous.unit_key, v.unit_key), (units[0],), edges, note)

    def birth(self, v):
        # Generic birth narrative control. The naming and at least one parent
        # edge must be witnessed in the same verse.
        children = [t.norm_key for t in v.tokens if re.search("(?:起名叫|名叫)$", v.text[:t.start])]
        if len(children) != 1:
            return
        child = self.at(v, children[0])
        if not child:
            return
        edges = []
        for p, _ in self.adjacent(child, "U", v.unit_key):
            if self.g.sex.get(p) in ("男", "女"):
                edges.append(Link(child, p, "F" if self.g.sex[p] == "男" else "M", (v.unit_key,)))
        if edges:
            yield Episode("birth", child, (v.unit_key,), (), tuple(edges), f"這節經文記下孩子的名字是{children[0]}。")
