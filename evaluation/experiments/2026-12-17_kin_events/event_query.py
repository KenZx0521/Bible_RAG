"""Resolve a retrieved role, then traverse its episode without changing global identity."""
from dataclasses import asdict
import re

from anchors import verses
from family import ordered
from solve import verse_ref

RELATION = {"M": "母親", "F": "父親", "FM": "祖母", "FF": "祖父", "FFM": "曾祖母",
            "MF": "外祖父", "FFE": "伯祖父（祖父的哥哥）", "E": "哥哥",
            "H": "同父異母的兄弟", "FH": "叔伯", "O": "同父同母的哥哥"}
PERSON = r"([一-鿿‧]{2,8})"
WHICH = r"的[甚什]麼人"
KIN = r"是[甚什]麼(?:親屬)?關係"


def grams(text):
    return set(re.findall("(?=([一-鿿]{2}))", text.replace("地觀看", "觀看").replace("着", "著")))


def paths(edges, start, end, seen=()):
    if start == end:
        yield ()
    elif len(seen) < 3:
        for edge in edges:
            if edge.src == start and edge.dst not in (*seen, start):
                for tail in paths(edges, edge.dst, end, (*seen, start)):
                    yield (edge, *tail)


def endpoints(index, event, q):
    """Return ordered node pairs. An event participant is not necessarily the requested relative."""
    kind, actor = event.kind, event.actor
    nodes = {n for e in event.edges for n in (e.src, e.dst)}

    def named(name):
        return [n for n in nodes if index.name(n) == name and n != actor]

    if kind == "wife":
        hit = re.search(r"(?:那個|那位|這個|這位)女人，?是" + PERSON + WHICH + "$", q)
        if not hit:
            hit = re.search(r"(?:女人|婦人)[和與跟]([一-鿿‧]{2,8}?)的?(?:親屬)?關係為何$", q)
        if hit:
            for p in named(hit[1]):
                yield p, actor
    elif kind == "office":
        hit = re.search(r"(?:^|[，。])" + PERSON + r"是[這那](?:個|位)少年人" + WHICH + "$", q)
        # Distinguish a hired youth from the householder's own son.
        employed = re.search("利未(?:人|少年)", q) and not re.search("親生|(?:自己|本人|他)的兒子", q)
        if hit and event.context in q and "祭司" in q and employed:
            for p in named(hit[1]):
                yield actor, p
    elif kind == "dialogue":
        hit = re.search(r"(?:婦人|女人)，?她的父親是" + event.context + PERSON + WHICH + "$", q)
        if hit:
            for p in named(hit[1]):
                for edge in event.edges:
                    if edge.src == actor and edge.role == "F":
                        yield p, edge.dst
    elif kind == "earlier_child":
        hit = re.search(r"[這那]個孩子[和與]" + PERSON + KIN + "$", q)
        # Illness alone cannot identify a deceased older sibling.
        death = re.search("死了|離世|夭折|病逝|過世|不治身亡", q)
        contrary = re.search("康復|痊癒|存活|救活|甦醒|復活|(?:沒[有]?|未|不)(?:死|離世|夭折|過世)", q)
        if hit and event.context in q and death and not contrary:
            for p in named(hit[1]):
                yield p, actor
    elif kind == "mother":
        hit = re.search(r"婦女(?:當)?中，(?:哪一位|誰)是(?:十二)?使徒中?" + PERSON +
                        r"的(?:親人|親屬)[？?](?:她是\1" + WHICH + "|兩人" + KIN + ")$", q)
        if hit:
            for p in named(hit[1]):
                yield p, actor
    elif kind == "daughter":
        # The daughter greets the returning parent. The person being
        # greeted would lead to a different kinship question.
        hit = re.search(r"迎接他(?:的)?那(?:個人|一位)，?[和與跟](.+?)(?:那些人|幾個人)，?[是有][什甚]麼親屬關係$", q)
        if hit and re.search("趕走|趕逐|趕出", hit[1]):
            for edge in event.edges:
                if edge.role == "H":
                    yield actor, edge.dst
    elif kind == "birth":
        hit = re.search(r"[，。]" + PERSON + r"是[這那]個孩子" + WHICH + "$", q)
        if hit and re.search("出生|生了|起名", q):
            for p in named(hit[1]):
                yield actor, p


def grounded(index, event, q, seen):
    g = index.g
    # Require the retrieved text itself, including both sides of a plural question.
    for u in event.scene:
        text = seen.get(u)
        # A pericope can start halfway through a verse. Accept the complete
        # birth clause after a sentence break, never a fragment of that clause.
        if not text or not g.verses.get(u):
            return False
        if text != g.verses[u] and not (event.kind == "earlier_child" and u == event.scene[0]
                                       and g.verses[u].endswith("。" + text) and "妻給" in text
                                       and "所生的孩子" in text):
            return False
    clues = grams(q)
    overlaps = [clues & grams(seen[u]) for u in event.scene]
    if event.kind == "birth":
        clues -= grams("生了一個兒子起名叫這個孩子") | grams(index.name(event.actor))
        return len(clues & grams(seen[event.scene[0]])) >= 3
    if event.kind == "daughter":
        if not all(len(group) >= 3 for group in overlaps):
            return False
        if any(quote not in seen[event.scene[1]] for quote in re.findall("「([^」]+)」", q)):
            return False
    if event.kind == "wife" and len(overlaps) > 1 and not all(overlaps):
        return False
    return len(set.union(*overlaps)) >= 4


def render(index, event, path, seen):
    g = index.g
    code = "".join(edge.role for edge in path)
    if code not in RELATION:
        return None
    ids = [path[0].src, *(e.dst for e in path)]
    if any(p in g.people and g.people[p]["kin_conflict"] for p in ids):
        return None
    units = ordered(event.scene, event.evidence, *(edge.units for edge in path))
    if any(not g.verses.get(u) for u in units):
        return None
    units = sorted(units, key=g.corpus.position.__getitem__)
    names = list(map(index.name, ids))
    left, right = names[0], names[-1]
    steps = [f"{names[i+1]}是{names[i]}的{RELATION[edge.role]}。" for i, edge in enumerate(path)]
    conclusion = f"{right}是{left}的{RELATION[code]}。"
    if code == "FH":
        steps = [f"這群人是{names[1]}同父異母的兄弟。"]
        conclusion = "他們是這位女兒的叔伯，她是他們的姪女。"
    reasoning = event.identification + ("".join(steps) + "因此" if len(path) > 1 else "") + conclusion
    quotes = "事件與親屬關係所據經文\n" + "\n".join(f"{verse_ref(u)}　{g.verses[u]}" for u in units)
    full = quotes + "\n由事件辨識與家庭關係推得\n" + reasoning
    refs = "、".join(map(verse_ref, units))
    return dict(kind=event.kind, actor=event.actor, ids=ids, names=names, units=list(units),
                outside=[u for u in units if u not in seen], scene=list(event.scene),
                path=[asdict(e) for e in path], code=code, quotes=quotes, full=full,
                answer=f"{reasoning}（{refs}）")


def resolve_event(index, solver, question, sources, previous):
    if previous["full"] or previous["status"] not in ("first", "second", "intent", "missing", "no_path"):
        return None
    q = question.rstrip("？?。")
    if re.search(r"是否|何時|(?<!關係)為何|為什麼|還有|幾歲|分別|哪裏人|哪裡人|不是|並且|姓名|叫[什甚]麼|活下來|病好了|沒死|沒有死", q):
        return None
    seen = verses(sources)
    stated = {x for x in solver.names(q) if len(x) > 1 and x in index.g.by_name}
    matches = []
    for event in index.items:
        for start, end in endpoints(index, event, q):
            if event.kind != "mother" and re.search("[？?]", q):
                continue
            if not grounded(index, event, q, seen):
                continue
            for path in paths(event.edges, start, end):
                if not path:
                    continue
                row = render(index, event, path, seen)
                if not row:
                    continue
                if any(not any(name in index.g.verses[u] for u in row["units"]) for name in stated):
                    continue
                matches.append(row)
    return matches[0] if len(matches) == 1 else None
