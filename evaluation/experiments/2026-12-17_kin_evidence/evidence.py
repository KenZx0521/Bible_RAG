"""Read-only research view. Compile from the frozen Person graph and PDF-derived layers."""
from collections import Counter, defaultdict
import json
import re

from ragdata.kg.kin_evidence import explicit_roles, named_claims, resolve, son_lists, witnesses
from ragdata.kg.kin_extract import extract
from ragdata.kg.kin_tokens import corpus

from family import Edge, Family, ordered
from reader import GRAPH, STORE, TEXT, load

BUILD = "b20261103_615c1ceb"
KINDS = {"P": "PARENT_OF", "S": "SPOUSE_OF", "B": "SIBLING_OF"}


def inputs():
    layers = json.loads((STORE / "releases" / f"{BUILD}.json").read_text())["layers"]
    if layers["graph"] != GRAPH.name or layers["text"] != TEXT.name:
        raise ValueError("incompatible graph and text")
    kg0 = STORE / "layers/kg0" / layers["kg0"]
    c = corpus(load(TEXT / "verse_units.jsonl"), load(TEXT / "name_spans.jsonl"),
               load(kg0 / "extra_spans.jsonl"))
    kings = json.loads((STORE / "layers/relations" / layers["relations"] / "regnal_layer.json").read_text())
    return c, kings


def only(group):
    return next(iter(group)) if len(group) == 1 else None


class EvidenceGraph(Family):
    def __init__(self, c, rulers=None):
        super().__init__("original")
        self.changes = []
        self.before = set(self.edges.values())
        self.index = witnesses(self.people)
        evidence = {(a, KINDS[k], b): e.units for (a, b, k), e in self.edges.items()}
        roles = explicit_roles(c, extract(c), self.people, evidence)
        for p, role in roles.items():
            self.tag(p, role.sex, role.units)
        for u, x, y in son_lists(c):
            a, b = (resolve(self.index, self.people, u, n) for n in (x, y))
            if (a, b, "P") in self.edges and u in self.edges[a, b, "P"].units:
                self.tag(b, "男", (u,))
        if rulers is not None:
            self.royal(rulers)
            self.reindex()
            self.local(c)
            self.parallel_lists(c)
            self.sisters(c)
            self.reindex()
        self.patched = set(self.edges.values()) - self.before
        self.validate()

    def tag(self, p, sex, units):
        if sex and p not in self.sex:
            self.sex[p], self.proof[p] = sex, tuple(units)

    def reindex(self):
        self.index = witnesses(self.people)
        self.adj.clear()
        self.by_name.clear()
        for p, person in self.people.items():
            for name in person["surfaces"]:
                self.by_name[name].add(p)
        for e in self.edges.values():
            if self.people[e.a]["kin_conflict"] or self.people[e.b]["kin_conflict"]:
                continue
            self.adj[e.a].append(("D" if e.op == "P" else e.op, e.b, e))
            self.adj[e.b].append(("U" if e.op == "P" else e.op, e.a, e))

    def log(self, action, a, b, units):
        self.changes.append(dict(rule=action, a=a, b=b, names=[self.name(a), self.name(b)], units=list(units)))

    def parents(self, p):
        return {a for a, b, k in self.edges if b == p and k == "P"}

    def lineage(self, p):
        found, todo = set(), [p]
        while todo:
            current = todo.pop()
            if current not in found:
                found.add(current)
                todo.extend(self.parents(current))
        return found

    def put(self, a, b, op, units):
        if op != "P":
            a, b = sorted((a, b))
        key = (a, b, op)
        if key in self.edges:
            units = ordered(self.edges[key].units, units)
        self.edges[key] = Edge(a, b, op, tuple(units))

    def eligible(self, a, b):
        if not a or not b or a == b or any(self.people[p]["kin_conflict"] for p in (a, b)):
            return False
        if self.sex.get(a) and self.sex.get(b) and self.sex[a] != self.sex[b]:
            return False
        if a in self.lineage(b) or b in self.lineage(a):
            return False
        if any({x, y} == {a, b} for x, y, _ in self.edges):
            return False
        pa, pb = self.parents(a), self.parents(b)
        if pa & pb and self.name(a) == self.name(b):
            return False
        for sex in ("男", "女"):
            if len({p for p in pa | pb if self.sex.get(p) == sex}) > 1:
                return False
        return True

    def link(self, drop, keep, rule, units):
        if not self.eligible(drop, keep):
            return False
        self.log(rule, drop, keep, units)
        old, new = self.people.pop(drop), self.people[keep]
        for field in ("surfaces", "mention_units"):
            new[field] = ordered(new[field], old[field])
        for key, e in list(self.edges.items()):
            if drop in key[:2]:
                del self.edges[key]
                self.put(keep if e.a == drop else e.a, keep if e.b == drop else e.b, e.op, e.units)
        self.identity[keep] = ordered(self.identity.get(keep, ()), self.identity.pop(drop, ()), units)
        if drop in self.sex:
            self.tag(keep, self.sex.pop(drop), self.proof.pop(drop))
        return True

    def royal(self, table):
        # A record must share a regnal verse and, where recorded, the right parent.
        # A second alias needs a shared parent and either a shared child or an explicit rename.
        kings = {n["id"]: n for n in table["nodes"] if not n["pending"]}
        bound = {}
        for kid, king in kings.items():
            names = set([king["name"], *king["aliases"]])
            pool = {p for n in names for p in self.by_name.get(n, ()) if not self.people[p]["kin_conflict"]}
            held = {p for p in pool if set(self.people[p]["mention_units"]).intersection(king["evidence"])}
            father = king["fields"].get("father", [None])[0]
            if father:
                matched = {p for p in held if any(father in self.people[a]["surfaces"] for a in self.parents(p))}
                held = matched or {p for p in held if not any(self.sex.get(a) == "男" for a in self.parents(p))}
            if len(held) == 2:
                x, y = sorted(held)
                parents = self.parents(x) & self.parents(y)
                children = {p for d, p, _ in self.adj[x] if d == "D"} & {p for d, p, _ in self.adj[y] if d == "D"}
                rename = [u for u in king["evidence"] if any(
                    re.search(re.escape(self.name(a)) + r"[^。]{0,24}改名叫" + re.escape(self.name(b)), self.verses[u])
                    for a, b in ((x, y), (y, x)))]
                if self.name(x) != self.name(y) and parents and (children or rename):
                    proof = ordered(rename, *(self.edges[min(parents), p, "P"].units[:1] for p in (x, y)),
                                    *(self.edges[p, min(children), "P"].units[:1] for p in (x, y) if children))
                    if self.link(y, x, "royal_alias", proof):
                        held = {x}
                        self.reindex()
            if len(held) == 1:
                bound[kid] = only(held)

        # A homonym without an anchor may have been split across nearby verses.
        # Use a unique king in that book, a unique named son of another person
        # there, and a chapter-local family fragment with explicit royal context.
        for kid, king in kings.items():
            if kid in bound or king["fields"].get("father") or len(king["evidence"]) != 1:
                continue
            name = king["name"]
            u, = king["evidence"]
            book, chapter = u.split(".")[0] + ".", u.rsplit(".", 1)[0] + "."
            others = [n for n in kings.values() if n["id"] != kid and name in [n["name"], *n["aliases"]]]
            if not others or any(v.startswith(book) for n in others for v in n["evidence"]):
                continue
            pool = self.by_name.get(name, set()) - set(bound.values())
            head = only({p for p in pool if any(v.startswith(book) and "兒子" + name in self.verses[v]
                         for a in self.parents(p) for v in self.edges[a, p, "P"].units)})
            local = {p: [v for v in self.people[p]["mention_units"] if v.startswith(chapter)] for p in pool}
            other = only({p for p, vs in local.items() if not self.parents(p) and len(vs) >= 2
                          and len(vs) == len(self.people[p]["mention_units"]) and any("王" in self.verses[v] for v in vs)})
            if head and other and self.sex.get(head) == "男":
                proof = ordered(self.proof[head], [v for v in local[other] if "王" in self.verses[v]][:1], [u])
                if self.link(other, head, "royal_fragment", proof):
                    bound[kid] = head
                    self.reindex()

        mapped = Counter(bound.values())
        bound = {kid: p for kid, p in bound.items() if mapped[p] == 1}
        self.rulers = bound
        for kid, p in bound.items():
            for u in kings[kid]["evidence"]:
                names = self.people[p]["surfaces"]
                if any(self.verses[u].startswith(n + "登基") and not self.index.get((u, n)) for n in names):
                    self.people[p]["mention_units"] = ordered(self.people[p]["mention_units"], [u])
                    self.log("accession", p, p, (u,))
        for parent, child, kind, u in table["edges"]:
            if kind != "son" or parent not in bound or child not in bound:
                continue
            a, b = bound[parent], bound[child]
            if (a, b, "P") in self.edges or b in self.lineage(a):
                continue
            if (self.name(a) not in self.verses[u] or "他兒子" + self.name(b) not in self.verses[u]
                    or self.sex.get(a) == "女" or self.sex.get(b) == "女"):
                continue
            rivals = {p for p in self.parents(b) if self.sex.get(p) != "女"}
            units = (u,)
            if rivals:
                old = only(rivals)
                if not old or self.name(old) != self.name(a) or old not in mapped:
                    continue
                prior = self.edges[old, b, "P"]
                if not all(v.startswith(u.split(".")[0] + ".") and
                           self.name(a) + "的兒子" + self.name(b) in self.verses[v] for v in prior.units):
                    continue
                self.log("detach_homonym", old, b, prior.units)
                del self.edges[old, b, "P"]
                units = ordered(units, prior.units)
                self.people[old]["mention_units"] = [v for v in self.people[old]["mention_units"] if v not in units]
            self.log("royal_son", a, b, units)
            self.put(a, b, "P", units)
            self.tag(b, "男", (u,))
            for p in (a, b):
                self.people[p]["mention_units"] = ordered(self.people[p]["mention_units"], units)

    def local(self, c):
        # If one endpoint is missing, two occurrences of the same ordered
        # name pair in one chapter can supply each other's anchor.
        grouped = defaultdict(list)
        for claim in named_claims(c):
            chapter = claim.unit.rsplit(".", 1)[0]
            grouped[chapter, claim.head, claim.tail, claim.relation].append(claim)
        for (_, x, y, op), claims in grouped.items():
            first = claims[0]
            units = ordered([claim.unit for claim in claims])
            endpoints = []
            for n in (x, y):
                held = set().union(*(self.index.get((u, n), ()) for u in units))
                p = only(held)
                if not held and first.rule == "given_as_wife" and n == y:
                    p = only(self.by_name.get(n, set()))
                if not held and n not in self.by_name and first.rule in ("named_mother", "named_wife"):
                    p = "local/" + first.unit + "/" + n
                endpoints.append(p)
            a, b = endpoints
            if not a or not b or a == b or (a not in self.people and b not in self.people):
                continue
            if any(p in self.people and self.people[p]["kin_conflict"] for p in endpoints):
                continue
            if any(s and self.sex.get(p, s) != s for p, s in ((a, first.head_sex), (b, first.tail_sex))):
                continue
            if op == "P" and ((a, b, op) in self.edges or b in self.lineage(a)):
                continue
            if op == "S" and (min(a, b), max(a, b), op) in self.edges:
                continue
            if op == "P" and self.parents(b):
                sex = first.head_sex or self.sex.get(a)
                if (not sex or len(self.parents(b)) > 1 or any(self.sex.get(p) == sex for p in self.parents(b))
                        or (not first.head_sex and any(p not in self.sex for p in self.parents(b)))):
                    continue
            for p, n, sex in [(a, x, first.head_sex), (b, y, first.tail_sex)]:
                if p not in self.people:
                    self.people[p] = dict(label=n, surfaces=[n], mention_units=units, kin_conflict=False)
                self.people[p]["mention_units"] = ordered(self.people[p]["mention_units"], units)
                self.tag(p, sex, units)
            self.put(a, b, op, units)
            self.log(first.rule, a, b, units)
        self.reindex()

    def sisters(self, c):
        for prev, v, nxt in zip(c.verses, c.verses[1:], c.verses[2:]):
            if len({(r.book_id, r.chapter) for r in (prev, v, nxt)}) != 1:
                continue
            if not v.text.startswith("他們的姊妹是") or not re.fullmatch(
                    r"(?:[一二三四五六七八九十]+子[^，。]+[，。]){2,}", prev.text):
                continue
            brothers = [resolve(self.index, self.people, prev.unit_key, t.norm_key) for t in prev.tokens]
            if not all(brothers) or len(brothers) < 2 or not set.intersection(*(self.parents(p) for p in brothers)):
                continue
            for t in v.tokens:
                if t.start >= v.text.find("。"):
                    break
                units = [prev.unit_key, v.unit_key]
                pid = resolve(self.index, self.people, v.unit_key, t.norm_key)
                if not pid and nxt.text.startswith(t.norm_key + "生") and not self.index.get((v.unit_key, t.norm_key)):
                    pid = resolve(self.index, self.people, nxt.unit_key, t.norm_key)
                    units.append(nxt.unit_key)
                if not pid or pid in brothers or self.sex.get(pid) == "男":
                    continue
                for p in brothers:
                    if pid in self.lineage(p) or p in self.lineage(pid):
                        continue
                    self.put(p, pid, "B", units)
                    self.tag(pid, "女", units)
                    self.people[pid]["mention_units"] = ordered(self.people[pid]["mention_units"], [v.unit_key])
                    self.log("sister_list", p, pid, units)

    def parallel_lists(self, c):
        # Require both sons, in birth order, and a named subject that explicitly
        # introduces his sons in the immediately preceding verse.
        for v, nxt in zip(c.verses, c.verses[1:]):
            if v.book_id != nxt.book_id or v.chapter != nxt.chapter or not v.tokens or len(nxt.tokens) < 2:
                continue
            subject = v.tokens[0]
            if subject.start or "他兒子" not in v.text[subject.end:]:
                continue
            one, two = nxt.tokens[:2]
            if not re.fullmatch("長子(?:名叫|叫|是)", nxt.text[:one.start]):
                continue
            if not re.fullmatch("，次子(?:名叫|叫|是)", nxt.text[one.end:two.start]):
                continue
            name = subject.norm_key
            anchor = resolve(self.index, self.people, v.unit_key, name)
            if not anchor:
                continue
            matches = []
            for p in sorted(self.by_name[name] - {anchor}):
                for u in self.people[p]["mention_units"]:
                    text = self.verses[u]
                    if not re.search(re.escape(name) + "的長子(?:名叫|叫|是)" + re.escape(one.norm_key) +
                                     "，次子(?:名叫|叫|是)" + re.escape(two.norm_key), text):
                        continue
                    kids = [resolve(self.index, self.people, u, t.norm_key) for t in (one, two)]
                    if all((p, k, "P") in self.edges for k in kids):
                        matches.append((p, u, kids))
            if len(matches) == 1:
                p, u, kids = matches[0]
                if self.link(p, anchor, "parallel_sons", (v.unit_key, nxt.unit_key, u)):
                    for kid in kids:
                        self.people[kid]["mention_units"] = ordered(self.people[kid]["mention_units"], [nxt.unit_key])
                    self.reindex()


if __name__ == "__main__":
    graph = EvidenceGraph(*inputs())
    print("People", len(graph.people), "edges", len(graph.edges), "roles", Counter(graph.sex.values()))
    for change in graph.changes:
        print(change["rule"], change["names"], change["units"])
