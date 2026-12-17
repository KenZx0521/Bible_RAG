"""Recover only grounded names. Chapters and multi-person references constrain the path."""
from copy import copy
import re

from ragcommon import books
from family import ordered
from run import Grounded
from solve import decide, describe, verse_ref, verses_of

from anchors import MISS, verses


def chapter_in(q):
    mentions = re.findall(r"([\u4e00-\u9fff]{2,8})第\s*(\d+)\s*章", q)
    if len(mentions) != 1 or "家譜" not in q:
        return None
    title, number = mentions[0]
    return title, int(number)


def in_chapter(chapter, u):
    title, n = chapter
    book, number, _ = u.split(".", 2)
    return title.endswith(books.get_book(book).name) and int(number) == n


def within(g, chapter):
    """A query-local adjacency view. Do not change the compiled graph."""
    from collections import defaultdict
    view = copy(g)
    view.adj = defaultdict(list)
    for p, choices in g.adj.items():
        for d, b, e in choices:
            units = tuple(u for u in e.units if in_chapter(chapter, u))
            if units:
                view.adj[p].append((d, b, type(e)(e.a, e.b, e.op, units)))
    return view


def anchor(g, candidate, src):
    name, unit = candidate.get("person"), candidate.get("unit")
    if not name or not unit or not g.by_name.get(name):
        return None
    p = g.index.get((unit, name), set())
    if len(p) != 1 or g.people[next(iter(p))]["kin_conflict"]:
        return None
    for i, s in enumerate(src, 1):
        for verse in verses_of(s):
            if verse.unit == unit and name in verse.text:
                return name, f"{i}:{verse.first}", unit
    return None


def retry(g, q, sources, old, extra, names):
    plan = decide(q, old, names)
    if not plan or not extra:
        return None
    mode, x, y, _, _ = plan
    new = dict(old or {})
    evidence = []
    for j, key in enumerate(("first", "second") if mode == "pair" else ("first",)):
        hit = anchor(g, extra.get(key, {}), sources)
        if not hit:
            return None
        name, hint, unit = hit
        stated = names(q)
        original = (x, y)[j]
        if original in stated and name != original:
            return None
        if name not in stated:
            if mode == "pair":
                # A plural reference needs an attested group, verified again below.
                if not (j == 0 and re.search("兩個(?:兒子|孩子)", q)):
                    return None
            else:
                # A narrative clue must recur in the cited chapter near the name.
                lines = [text for u, text in verses(sources).items()
                         if u.rsplit(".", 1)[0] == unit.rsplit(".", 1)[0]]
                clues = set(re.findall(r"(?=([一-鿿]{5}))", q))
                if not any(clue in text for text in lines for clue in clues):
                    return None
                if "王" in q and not any(name + word in g.verses[unit] for word in ("登基", "作王")):
                    return None
        elif mode == "pair" and re.search("這個孩子|那個孩子|這個少年人|婦女當中|那個女人", q):
            # A named bystander is not an unnamed child, youth or woman.
            return None
        new[key], new[key + "_unit"] = name, hint
        evidence.append(unit)
    return new, evidence


def group_proof(solver, card, q, src):
    if not re.search("兩個(?:兒子|孩子)|兩兄弟", q):
        return []
    if card["status"] != "pair":
        return None
    g = solver.g
    a, b = card["ids"][0], card["ids"][-1]
    if "兩兄弟" in q and "兄弟" not in card["terms"][0] and "孫" not in "".join(card["terms"]):
        return None
    candidates = []
    for u, text in g.verses.items():
        if g.name(a) not in text or not ("的兒子是" in text or "的長子是" in text):
            continue
        for parent in g.parents(a):
            children = [(p, e) for d, p, e in g.adj[parent] if d == "D" and u in e.units]
            if len(children) != 2 or a not in {p for p, _ in children}:
                continue
            other = next(p for p, _ in children if p != a)
            if g.sex.get(other) != "男" or g.sex.get(a) != "男":
                continue
            # A pair attested together in a second passage and connected by the same relation.
            for source in src:
                vs = verses_of(source)
                for i, verse in enumerate(vs):
                    window = vs[i:i+2]
                    body = "".join(v.text for v in window)
                    if not (g.name(a) in body and g.name(other) in body and
                            re.search("兩個兒子|長子.{1,12}次子", body)):
                        continue
                    paths = g.paths(other, b)
                    if not paths or {path[2] for path in paths} != {card["kinds"]}:
                        continue
                    if any(describe(g, nodes, kinds) != describe(g, card["ids"], card["kinds"])
                           for nodes, _, kinds in paths):
                        continue
                    units = ordered([u], [v.unit for v in window])
                    candidates.append((other, units))
    if len({p for p, _ in candidates}) != 1:
        return None
    return min(candidates, key=lambda c: len(c[1]))


class Resolver(Grounded):
    def resolve(self, name, hint, q, verses):
        chapter = chapter_in(q)
        if not chapter:
            return super().resolve(name, hint, q, verses)
        eligible = {p for p in self.g.by_name.get(name, ()) if not self.g.people[p]["kin_conflict"] and
                    any(in_chapter(chapter, u) and name in self.g.verses[u]
                        for u in self.g.people[p]["mention_units"])}
        if name not in self.names(q):
            return []
        if len(eligible) > 1 and "祖父" in q and "孫子" in q:
            # Both names and both links must occur together. A missing path on
            # its own does not disqualify a namesake from another line.
            pair = re.search("家譜[，、](.+?)[和與](.+?)是[什甚]麼親屬關係", q)
            if pair and name in pair.groups():
                other = pair[2] if pair[1] == name else pair[1]
                joined = {p for p in eligible for b in self.g.by_name.get(other, ())
                          if not self.g.people[b]["kin_conflict"]
                          for nodes, edges, kinds in self.g.paths(p, b, True)
                          if kinds in ("DD", "UU") and all(self.g.sex.get(x) == "男" for x in nodes)
                          and any(name in self.g.verses[u] and other in self.g.verses[u]
                                  for u in set(edges[0].units) & set(edges[1].units))}
                if len(joined) == 1:
                    return sorted(joined)
        return sorted(eligible)

    def attach(self, q, src, reading, extra=None):
        chapter = chapter_in(q)
        solver = self if not chapter else Resolver(within(self.g, chapter))
        candidate = solver.render(q, src, reading)
        units = []
        if candidate["status"] in MISS:
            result = retry(self.g, q, src, reading, extra, solver.names)
            if result:
                proposed, units = result
                proposed_card = solver.render(q, src, proposed)
                if proposed_card["full"]:
                    candidate, reading = proposed_card, proposed
                else:
                    units = []
        if not candidate["full"]:
            return candidate, reading
        if candidate["status"] == "relative" and "誰的女兒" in q:
            target = candidate["ids"][-1]
            # The literal daughter's clause alone does not identify a king
            # of the same name. Withhold the global role and identity.
            scoped = copy(solver.g)
            for field in ("sex", "proof", "identity"):
                values = getattr(scoped, field).copy()
                values.pop(target, None)
                setattr(scoped, field, values)
            revised = Grounded(scoped).render(q, src, reading)
            if revised.get("ids") == candidate["ids"]:
                candidate = revised
        group = group_proof(solver, candidate, q, src)
        if group is None:
            return dict(status="unverified_group", full="", quotes="", rows=""), reading
        if group:
            other, proof = group
            units = ordered(units, proof)
            candidate["member"] = other
        if units and candidate["status"] == "relative":
            clues = set(re.findall(r"(?=([一-鿿]{5}))", q))
            chapters = {u.rsplit(".", 1)[0] for u in units}
            units = ordered(units, [u for u, text in verses(src).items()
                                    if u.rsplit(".", 1)[0] in chapters and any(x in text for x in clues)])
        if units:
            candidate["anchor_units"] = list(units)
            supplement = [u for u in units if u not in candidate["units"]]
            if supplement:
                candidate["full"] += "\n人物辨識所據經文\n" + "\n".join(
                    f"{verse_ref(u)}　{self.g.verses[u]}" for u in supplement)
        return candidate, reading
