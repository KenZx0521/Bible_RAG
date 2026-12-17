"""Extra claims with local evidence. No answers, prompts or question identifiers here."""
from collections import defaultdict
import re

from evidence import EvidenceGraph, only, ordered, resolve


class LinkedGraph(EvidenceGraph):
    def __init__(self, c, rulers):
        super().__init__(c, rulers)
        self.corpus = c
        self.fathers = {}
        for king in rulers["nodes"]:
            child = self.rulers.get(king["id"])
            record = king["fields"].get("father")
            if child and record:
                name, unit = record[:2]
                for p in self.parents(child):
                    if (name in self.people[p]["surfaces"] and unit in self.edges[p, child, "P"].units
                            and self.sex.get(p) != "女" and name + "的兒子" + self.name(child) in self.verses[unit]):
                        # This witness identifies a role in one family, not every namesake.
                        self.fathers[child, p] = unit
        self.pairs(c)
        self.reindex()
        self.households(c)
        self.shared_house(c)
        self.reindex()
        self.patched = set(self.edges.values()) - self.before
        self.validate()

    def shared_house(self, c):
        # Two passages may independently name sons at the same person's house.
        # Do not merge all namesakes. Require a common object in both narratives
        # and only bind the newly attested child to the verified household.
        houses = defaultdict(list)
        for v in c.verses:
            for token in v.tokens:
                if v.text[token.end:].startswith(("的家中", "的家裏", "的家裡")):
                    houses[token.norm_key].append(v)
        for name, records in houses.items():
            for v in records:
                children = [x.norm_key for x in v.tokens if re.search(
                    re.escape(name) + r"的家[中裏裡]，[^，。]{0,4}他兒子$", v.text[:x.start])]
                if len(children) != 1 or self.index.get((v.unit_key, children[0])):
                    continue
                objects = set(re.findall(r"的([一-鿿]{2})(?=接|抬|從|。|，)", v.text))
                matches = []
                for w in records:
                    if (v == w or not any("的" + word in w.text for word in objects)
                            or not re.search(re.escape(name) + "的(?:[一二兩三四五六七八九十]+個)?兒子", w.text)):
                        continue
                    p = self.held(w, name)
                    if p and any(d == "D" and w.unit_key in edge.units for d, _, edge in self.adj[p]):
                        matches.append((p, w.unit_key))
                if len(matches) == 1:
                    p, other = matches[0]
                    child = self.local_person(children[0], v.unit_key, "男")
                    self.connect(p, child, "P", (v.unit_key, other), "shared_house")

    def held(self, v, name):
        return resolve(self.index, self.people, v.unit_key, name)

    def local_person(self, name, unit, sex, extra=()):
        pid = f"mention/{unit}/{name}"
        if pid not in self.people:
            self.people[pid] = dict(label=name, surfaces=[name], mention_units=ordered([unit], extra),
                                    kin_conflict=False)
            self.tag(pid, sex, [unit])
        return pid

    def connect(self, a, b, kind, units, rule):
        if not a or not b or a == b or b in self.lineage(a) or a in self.lineage(b):
            return
        if any({a, b} == {x, y} for x, y, op in self.edges):
            return
        if kind == "P" and self.parents(b):
            return
        self.put(a, b, kind, units)
        self.log(rule, a, b, units)

    def pairs(self, c):
        # X 的妻懷孕 ... 生產 / ... 男孩子 / 她給孩子起名叫 Y.
        # Reject a second named adult in the intervening sentence, or a chapter change.
        for v, middle, last in zip(c.verses, c.verses[1:], c.verses[2:]):
            if not c.same_chapter(v, last) or middle.tokens or not last.tokens:
                continue
            if "生產" not in v.text or "生了男孩子" not in middle.text:
                continue
            fathers = [x.norm_key for x in v.tokens if v.text[x.end:].startswith("的妻懷孕")]
            y = last.tokens[0]
            if len(fathers) != 1 or not re.fullmatch("她給孩子(?:起名|取名)叫", last.text[:y.start]):
                continue
            a, b = self.held(v, fathers[0]), self.held(last, y.norm_key)
            if not a or not b or self.sex.get(a) != "男" or self.sex.get(b) == "女" or self.parents(b):
                continue
            units = (v.unit_key, middle.unit_key, last.unit_key)
            self.connect(a, b, "P", units, "birth_and_naming")
            if (a, b, "P") in self.edges:
                self.tag(b, "男", units)

        # A named couple with a confirmed spouse edge and two sons. A subsequent
        # reference to both sons is required to identify a deceased spouse.
        household = defaultdict(list)
        for v in c.verses:
            if len(v.tokens) < 4:
                continue
            x, y, a, b = v.tokens[:4]
            if (v.gap(0, 1) != "，他的妻名叫" or not re.fullmatch("；他兩個兒子，一個名叫", v.gap(1, 2))
                    or v.gap(2, 3) != "，一個名叫" or a.norm_key == b.norm_key):
                continue
            husband, wife = self.held(v, x.norm_key), self.held(v, y.norm_key)
            if not husband or not wife or (min(husband, wife), max(husband, wife), "S") not in self.edges:
                continue
            i = c.position[v.unit_key]
            death = only({r.unit_key for r in c.verses[i+1:i+6] if c.same_chapter(r, v)
                          and re.search(re.escape(a.norm_key) + "和" + re.escape(b.norm_key) + "二人也?死了", r.text)})
            if not death or any(self.by_name.get(n.norm_key) for n in (a, b)):
                continue
            for token in (a, b):
                child = self.local_person(token.norm_key, v.unit_key, "男", [death])
                self.connect(husband, child, "P", (v.unit_key,), "named_sons")
                household[v.book_id, token.norm_key].append((child, v.unit_key, death))

        for v in c.verses:
            for i, x in enumerate(v.tokens):
                found = household.get((v.book_id, x.norm_key), [])
                if len(found) != 1:
                    continue
                child, first, death = found[0]
                if c.position[v.unit_key] <= c.position[death]:
                    continue
                for y in v.tokens[i+1:i+3]:
                    if (re.fullmatch(r"的妻(?:[^，。；]{1,6}女子)?", v.text[x.end:y.start])
                            and v.text[y.end:].startswith("為妻")):
                        spouse = self.held(v, y.norm_key)
                        if spouse and self.sex.get(spouse) != "男":
                            self.connect(child, spouse, "S", (v.unit_key, first, death), "former_spouse")

    def households(self, c):
        # A co-parent pair already bound to a named child in two sources.
        # Match the named pair in the same chapter as a two-wife enumeration.
        couples = defaultdict(set)
        for child in self.people:
            for a in self.parents(child):
                for b in self.parents(child):
                    if self.sex.get(a) == "男" and self.sex.get(b) == "女":
                        couples[self.name(a), self.name(b)].add((a, b, child))
        for v, nxt in zip(c.verses, c.verses[1:]):
            if not c.same_chapter(v, nxt) or not nxt.text.startswith("他有兩個妻"):
                continue
            if len(nxt.tokens) < 2 or not re.match("他有兩個妻[：，]一名", nxt.text) or nxt.gap(0, 1) != "，一名":
                continue
            husband = only({x.norm_key for x in v.tokens if v.text[:x.start].endswith("名叫")})
            if not husband:
                continue
            start = c.position[nxt.unit_key]
            chapter = [r for r in c.verses[start:start+60] if c.same_chapter(nxt, r)]
            for i in (0, 1):
                w, other = nxt.tokens[i].norm_key, nxt.tokens[1-i].norm_key
                if other in self.by_name or w == other:
                    continue
                pairs = {(a, b) for a, b, _ in couples[husband, w]}
                if len(pairs) != 1:
                    continue
                a, b = only(pairs)
                if self.held(nxt, w) != b:
                    continue
                support = [r.unit_key for r in chapter if husband + "和妻" + w in r.text]
                other_support = [r.unit_key for r in chapter if husband in r.text and "他的妻" + other in r.text]
                if not support or not other_support:
                    continue
                child = min(p for _, _, p in couples[husband, w])
                units = ordered([v.unit_key, nxt.unit_key], support[:1], other_support[:1],
                                self.edges[a, child, "P"].units[:1], self.edges[b, child, "P"].units[:1])
                pid = self.local_person(other, nxt.unit_key, "女", other_support)
                self.connect(a, b, "S", units, "co_parents")
                self.connect(a, pid, "S", units, "other_spouse")
