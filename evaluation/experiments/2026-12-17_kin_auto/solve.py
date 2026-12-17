"""Ground an automatic reading, select a path and render only cited relations."""
import json
import re
import sys
from functools import cached_property

from family import Family, ordered
from reader import ROOT, contexts, digest, load, payload, read_questions, relevant, TEXT
from utils.kg.kin_card import verse_ref
from utils.kg.kin_read import verses_of
from utils.kg.kin_terms import Step, relation

PAIR = re.compile("親屬關係|親戚|血緣|[什甚]麼人|[什甚]麼關係|怎樣的關係")
DIRECT = {"曾祖父": "父父父", "曾祖母": "父父母", "外祖父": "母父", "外祖母": "母母",
          "祖父": "父父", "祖母": "父母", "父親": "父", "母親": "母", "父母之一": "親"}
ANCESTOR = re.compile("|".join(DIRECT))
NO = re.compile("是不是|是否|同一個?人|同一位|同名|哪幾位|分別是誰|幾個人|同個人")
TITLE = re.compile("^(?:以色列王|猶大王|先知|士師|祭司長?|王|亞甲族)")


def specific(query):
    if not relevant(query) or NO.search(query):
        return False
    return bool(PAIR.search(query) or re.search(r"祖父|祖母|父母之一|[父母]親[，、的他她叫是名]|丈夫.{0,8}兄弟", query))


def decide(q, reading, names):
    if not specific(q):
        return None
    item = reading or {}
    first, second = (TITLE.sub("", item.get(k, "").strip()).removesuffix("的") for k in ("first", "second"))
    hints = [item.get(k + "_unit", "") for k in ("first", "second")]
    # Deterministic parsing for explicit kin terms, including the subject of a nested lookup.
    if not PAIR.search(q):
        m = ANCESTOR.search(q)
        if "已故的丈夫" in q and "兄弟" in q:
            return ("relative", first, "", "配手足", hints)
        if m:
            steps = DIRECT[m.group()]
            suffix = q[m.end():]
            more = re.match(r"(?:，?[他她]?的|，[他她]的?)(父親|母親|父母之一)", suffix)
            if more:
                steps += DIRECT[more[1]]
            before = q[:m.start()].removesuffix("的")
            subject = next((x for x in names(q) if before.endswith(x)), None)
            if subject:
                if subject != first:
                    hints[0] = ""
                first = subject
            if "誰的女兒" in suffix or "誰的兒子" in suffix:
                steps += "親"
            return ("relative", first, "", steps, hints)
        return None
    # Direct two-name queries can be parsed without a model.
    match = re.fullmatch("(.+?)是(.+?)的[什甚]麼人[？?]?", q)
    if match and all(x in names(q) for x in match.groups()):
        if (first, second) != match.groups():
            hints = ["", ""]
        first, second = match.groups()
    # Repeated possessive noun phrases at the ends of two descriptive clauses.
    if first in ("", "none") or second in ("", "none"):
        clauses = re.findall("的([^，。？、]{2,6})(?:，|。|？)", q)
        written = [s for s in clauses if s in names(q)]
        if len(written) == 2:
            first, second = written
            hints = ["", ""]
    return ("pair", first, second, "", hints)


def describe(g, nodes, kinds):
    """What the final person is to the starting one. No automatic conversion of P to father."""
    sex = g.sex.get
    first, last = nodes[0], nodes[-1]
    if kinds in ("B", "UD"):
        return {"男": "兄弟", "女": "姊妹"}.get(sex(last), "兄弟姊妹")
    if kinds and set(kinds) == {"U"}:
        roles = "".join({"男": "父", "女": "母"}.get(sex(p), "?") for p in nodes[1:])
        terms = {"父": "父親", "母": "母親", "父父": "祖父", "父母": "祖母",
                 "母父": "外祖父", "母母": "外祖母", "父父父": "曾祖父", "父父母": "曾祖母",
                 "母父父": "外曾祖父（母親的祖父）"}
        if roles in terms:
            return terms[roles]
    if kinds == "DDD" and sex(last) == "男":
        return "曾孫"
    if kinds in ("UB", "UUD") and sex(nodes[1]) == "男":
        return {"男": "父親的兄弟（伯父或叔父，長幼未定）", "女": "姑母"}.get(sex(last), "父親的手足")
    if kinds in ("UBD", "UUDD"):
        parents = sex(nodes[1]), sex(nodes[-2])
        if parents == ("男", "男"):
            return "堂兄弟" if sex(first) == sex(last) == "男" else "堂兄弟姊妹"
        if "女" in parents:
            return "表兄弟" if sex(first) == sex(last) == "男" else "表兄弟姊妹"
    if kinds in ("UBS", "UUDS") and sex(nodes[1]) == "男" and sex(nodes[-2]) == "女" and sex(last) == "男":
        return "姑丈（父親姊妹的丈夫）"
    if kinds in ("SBS", "SUDS") and sex(first) == sex(last) == "男" and sex(nodes[1]) == sex(nodes[-2]) == "女":
        return "連襟（各自娶了一對姊妹）"
    if kinds == "US" and sex(nodes[1]) == "男" and sex(last) == "女":
        return "父親的妻子（不能單憑婚姻推出生母）"
    if kinds == "DS" and sex(nodes[1]) == "男" and sex(last) == "女":
        return "兒媳"
    terms = relation([Step({"U": "up", "D": "down", "B": "sibling", "S": "spouse"}[d]) for d in kinds])
    return terms.forward if terms else ""


class Solver:
    def __init__(self, graph):
        self.g = graph

    @cached_property
    def match(self):
        forms = set(self.g.by_name)
        forms.update(r["norm_key"] for r in load(TEXT / "name_spans.jsonl") if r["region"] == "body")
        return re.compile("|".join(re.escape(s) for s in sorted(forms, key=lambda s: (-len(s), s)) if s))

    def names(self, text):
        return set(self.match.findall(text))

    def resolve(self, name, hint, q, verses):
        g = self.g
        candidates = g.by_name.get(name, set())
        if not candidates:
            return []
        seen = {v.unit for _, v in verses if name in self.names(v.text)}
        stated = name in self.names(q)
        hint = re.fullmatch(r"\[?(\d+)\]?[：:](\d+)", hint)
        pinned = {v.unit for i, v in verses if hint and i == int(hint[1]) and
                  v.first <= int(hint[2]) <= v.last and v.unit in seen}
        if not stated and not pinned and len(candidates) == 1 and hint:
            # Repair a bad verse number only within the cited passage, with a verbatim clue.
            snippets = set(re.findall(r"(?=([\u4e00-\u9fff]{3}))", q))
            pinned = {v.unit for i, v in verses if i == int(hint[1]) and v.unit in seen
                      and any(clue in v.text for clue in snippets)}
        if not stated and not pinned:
            return []
        scores = {}
        for p in candidates:
            person = g.people[p]
            if person["kin_conflict"]:
                continue
            held = set(person["mention_units"])
            if not stated and not (held & pinned):
                continue
            s = 10 * bool(held & pinned) + min(4, len(held & seen))
            if s or len(candidates) == 1:
                scores[p] = s
        best = max(scores.values(), default=0)
        return sorted(p for p, s in scores.items() if s == best)

    def select(self, q, sources, reading):
        g = self.g
        plan = decide(q, reading, self.names)
        if not plan:
            return "intent", None
        mode, x, y, chain, hints = plan
        verses = [(i, v) for i, s in enumerate(sources, 1) for v in verses_of(s)]
        extra = []
        subject = re.fullmatch(r"(.+?)的(父親|母親)和(.+?)(?:之間)?，.{0,10}親屬關係.*", q)
        if mode == "pair" and subject and subject[1] in self.names(q) and subject[3] in self.names(q):
            x, y = subject[1], subject[3]
            anchors = self.resolve(x, "", q, verses)
            pairs = [(p, es) for a in anchors for p, es in g.neighbors(a, subject[2][0])]
            left = [p for p, _ in pairs]
            if len(pairs) == 1:
                extra = pairs[0][1]
            hints = ["", ""]
        else:
            left = self.resolve(x, hints[0], q, verses)
        if len(left) != 1:
            return "first", None
        if mode == "pair":
            right = self.resolve(y, hints[1], q, verses)
            if len(right) != 1 or left == right:
                return "second", None
            paths = g.paths(left[0], right[0], "血緣" in q)
            if not paths:
                return "no_path", None
            if len({(p[2], describe(g, p[0], p[2])) for p in paths}) > 1:
                return "ambiguous", None
            nodes, edges, kinds = min(paths, key=lambda p: p[0])
            return "pair", (nodes, (*edges, *extra), kinds, "")
        nodes, edges = [left[0]], []
        steps = re.findall(r"手足|.", chain)
        for step in steps:
            opts = [(p, es) for p, es in g.neighbors(nodes[-1], step) if p not in nodes]
            if step == "配" and "已故" in q:
                opts = [(p, es) for p, es in opts if any(re.search(re.escape(g.name(p)) + r"[^，。；]{0,8}死了", g.verses[u])
                        for u in g.people[p]["mention_units"])]
            if len(opts) != 1:
                return "ambiguous" if opts else "missing", None
            p, es = opts[0]
            nodes.append(p)
            edges.extend(es)
        kinds = "".join("U" if c in "親父母" else "S" if c == "配" else "B" for c in steps)
        return "relative", (nodes, edges, kinds, chain)

    def render(self, q, sources, reading):
        g = self.g
        status, selected = self.select(q, sources, reading)
        if not selected:
            return {"status": status, "quotes": "", "rows": "", "full": ""}
        nodes, edges, kinds, chain = selected
        labels = {}
        path_ids = ordered(nodes, [p for e in edges for p in (e.a, e.b)])
        for pid in path_ids:
            label = g.name(pid)
            if sum(g.name(p) == label for p in path_ids) > 1:
                unit = next(e.units[0] for e in edges if pid in (e.a, e.b))
                label += "（" + verse_ref(unit) + "）"
            labels[pid] = label
        lines, selected_units = [], []
        if chain.startswith("配") and "已故" in q:
            selected_units.extend(u for u in g.people[nodes[1]]["mention_units"]
                                  if re.search(re.escape(g.name(nodes[1])) + r"[^，。；]{0,8}死了", g.verses[u]))
        for edge in edges:
            a, b = labels[edge.a], labels[edge.b]
            term = {"P": {"男": "父親", "女": "母親"}.get(g.sex.get(edge.a), "父母之一"),
                    "B": "手足", "S": "配偶"}[edge.op]
            # Preserve all verses of cross-verse patches. One excerpt per ordinary edge.
            units = edge.units if edge in g.patched else edge.units[:1]
            selected_units.extend(units)
            lines.append(f"{a} 是 {b} 的{term}（{'、'.join(map(verse_ref, units))}）")
        for p in path_ids:
            if p in g.proof:
                lines.append(f"{labels[p]}（{g.sex[p]}，{'、'.join(map(verse_ref, g.proof[p]))}）")
            if p in g.identity:
                lines.append(f"{labels[p]} 跨處對應依據（{'、'.join(map(verse_ref, g.identity[p]))}）")
        conclusion = []
        if status == "pair":
            for seq, way in [(nodes, kinds), (nodes[::-1], kinds[::-1].translate(str.maketrans("UD", "DU")))]:
                term = describe(g, seq, way)
                if term:
                    conclusion.append(f"{labels[seq[-1]]} 是 {labels[seq[0]]} 的{term}。")
        else:
            for i in range(1, len(nodes)):
                term = describe(g, nodes[:i+1], kinds[:i])
                if term:
                    conclusion.append(f"{labels[nodes[i]]} 是 {labels[nodes[0]]} 的{term}。")
            if chain.endswith("親") and len(nodes) > 2:
                conclusion.append(f"另外，{labels[nodes[-2]]} 的親代有 {labels[nodes[-1]]}。")
        units = ordered(selected_units)
        quotes = "關係所據經文\n" + "\n".join(f"{verse_ref(u)}　{g.verses[u]}" for u in units)
        block = quotes + "\n關係紀錄\n" + "\n".join(lines)
        full = block + ("\n沿上述路徑推得\n" + "\n".join(conclusion) if conclusion else "")
        return {"status": status, "ids": list(nodes), "kinds": kinds, "terms": conclusion,
                "names": [labels[p] for p in nodes], "units": units, "quotes": quotes,
                "rows": block, "full": full}


def compute(name):
    qs, src = read_questions(name), contexts(name)
    reads = {r["qid"]: r for r in load(ROOT / (name + "_readings.jsonl"))}
    assert reads.keys() == {k for k, q in qs.items() if relevant(q)}
    old, new = Solver(Family("original")), Solver(Family())
    result = {}
    for k, q in qs.items():
        row = reads.get(k)
        if row:
            assert row["key"] == digest(payload(q, src[k]))
        query = row["query"] if row else None
        before = old.render(q, src[k], query)
        item = new.render(q, src[k], query)
        result[k] = {**item, "original": before["full"], "old_status": before["status"],
                     "old_names": before.get("names", [])}
        if item["full"] or before["full"] or (name == "v3" and "KIN" in k):
            print(k, before["status"], item["status"], item.get("names"), item.get("terms"))
    (ROOT / (name + "_cards.json")).write_text(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    compute(sys.argv[1])
