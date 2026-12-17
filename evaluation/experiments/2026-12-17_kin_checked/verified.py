"""Closed set of supported questions. Abstentions go to the unchanged D1 generator."""
import re

from anchors import verses
from family import ordered
from resolve import group_proof, in_chapter, chapter_in
from solve import DIRECT, decide, describe, verse_ref

ASK = r"(?:是誰|叫[什甚]麼名字|叫[什甚]麼|名叫[什甚]麼|名字是[什甚]麼)"
FOLLOW = {
    "": (),
    "經文說她是甚麼身分": ("status",),
    "是哪裏人": ("place",),
    "她是哪裏人": ("place",),
    "是誰的女兒": ("daughter",),
    "她是誰的女兒": ("daughter",),
    "她是哪裏人、誰的女兒": ("place", "daughter"),
    "是哪一個支派的人": ("tribe",),
}
STOP = re.compile(r"為何|怎麼|如何|時候[？?]|何時|幾歲|多少|哪一年|為什麼|為甚麼|還有|請列|並說明|指出原因|幾年|並且|哪一卷")


def answer(text, units, category, **fields):
    units = list(ordered(units))
    refs = "、".join(map(verse_ref, units))
    return dict(reason=category, answer=f"{text}（{refs}）", units=units, fields=fields)


def skip(reason):
    return dict(reason=reason, answer=None)


def question_form(q, chain):
    cleaned = q.replace("什麼", "甚麼").replace("哪裡", "哪裏").replace("身份", "身分")
    parts = re.split("[？?]", cleaned.rstrip("？?。"))
    if len(parts) > 2 or (len(parts) == 2 and parts[1] not in FOLLOW):
        return None
    extra = FOLLOW[parts[1]] if len(parts) == 2 else ()
    if chain.endswith("親") != ("daughter" in extra):
        return None
    stem = parts[0]
    relation = chain.removesuffix("親")
    # Parenthetic glosses must describe exactly the requested line.
    for gloss in re.findall(r"（([^）]+)）", stem):
        words = re.findall(r"祖父|祖母|父親|母親", gloss)
        if not re.fullmatch(r"[他她]?(?:(?:祖父|祖母|父親|母親)的?)+", gloss):
            return None
        if "".join(DIRECT[w] for w in words) != relation:
            return None
    stem = re.sub("（[^）]+）", "", stem)
    for label, path in DIRECT.items():
        if path == relation and re.search("的" + label + ASK + "$", stem):
            return label, extra
        for tail in ("父親", "母親"):
            if path + DIRECT[tail] == relation and re.search("的" + label + "，?[他她]?的" + tail + ASK + "$", stem):
                return next((k for k, v in DIRECT.items() if v == relation), ""), extra
    return None


def details(g, units, target, parent, needs):
    # Never recover a daughter's parent from a different person's same-named role.
    fields = {}
    for field in needs:
        hits = set()
        for u in units:
            text = g.verses[u]
            if field == "status" and "母親是寡婦，名叫" + target in text:
                hits.add("寡婦")
            if field == "tribe":
                v = g.corpus.verse(u)
                for x in v.tokens:
                    if text[x.end:].startswith("人" + target + "的兒子"):
                        hits.add(x.norm_key)
            clause = re.search("母親名叫" + re.escape(target) + "，是([^，。；]+)", text)
            if not clause:
                continue
            value = clause[1]
            if field == "place":
                # Distinguish a hometown from a father's demonym.
                m = re.fullmatch("([一-鿿]{1,8}?)人", value)
                if m:
                    hits.add((m[1], False))
                m = re.fullmatch("([一-鿿]{1,8}?)人" + re.escape(parent) + "的女兒", value) if parent else None
                if m:
                    hits.add((m[1], True))
            if field == "daughter" and value.endswith("的女兒"):
                hits.add(value[:-3].rsplit("人", 1)[-1])
        if len(hits) != 1:
            return None
        fields[field] = hits.pop()
    if "daughter" in needs and fields["daughter"] != parent:
        return None
    return fields


def narrative(g, q, src, pid):
    """Only infer an unstated ruler from a nearby matching D1 passage."""
    lines = verses(src)
    clues = set(re.findall(r"(?=([一-鿿]{5}))", q))
    found = []
    for u in g.people[pid]["mention_units"]:
        if u not in lines or g.name(pid) not in lines[u] or "王" not in lines[u]:
            continue
        for v, text in lines.items():
            if v.rsplit(".", 1)[0] != u.rsplit(".", 1)[0] or not any(x in text for x in clues):
                continue
            i, j = g.corpus.position[u], g.corpus.position[v]
            if 0 <= j - i <= 5 and not any("登基" in w.text for w in g.corpus.verses[i+1:j+1]):
                found.append((sum(x in text for x in clues), u, v))
    return max(found)[1:] if found else ()


def relative(solver, q, src, card, chain):
    g, ids, units = solver.g, card["ids"], card["units"]
    names = [g.name(p) for p in ids]
    if chain == "配手足":
        if not re.fullmatch(r"[^？?]*已故的丈夫有一個兄弟，" + ASK + "[？?]?", q):
            return skip("extra_question")
        wife, husband, sibling = ids
        if (g.sex.get(husband) != "男" or g.sex.get(sibling) != "男" or
                not any(x["rule"] == "former_spouse" and x["a"] == husband and x["b"] == wife
                        for x in g.changes) or not g.parents(husband) & g.parents(sibling)):
            return skip("former_spouse")
        witnesses = [u for u, t in verses(src).items() if names[0] in t
                     and (solver.names(q) & (solver.names(t) - {names[0]})) and "腳" in t]
        if names[0] not in solver.names(q) and not witnesses:
            return skip("implicit_subject")
        return answer(f"{names[0]}已故的丈夫是{names[1]}，{names[1]}的兄弟叫{names[2]}。",
                      ordered(witnesses[:1], units), "spouse_sibling", spouse=names[1], sibling=names[2])

    form = question_form(q, chain)
    if not form or len(ids) != len(chain) + 1 or card["kinds"] != "U" * len(chain):
        return skip("extra_question")
    label, needs = form
    anchors = ()
    if names[0] not in solver.names(q):
        anchors = narrative(g, q, src, ids[0]) if "王" in q else ()
        if not anchors:
            return skip("implicit_subject")
    line = chain.removesuffix("親")
    for i, role in enumerate(line):
        child, parent = ids[i:i+2]
        role_sex = g.sex.get(parent)
        if role == "父" and not role_sex and g.fathers.get((child, parent)) in units:
            continue
        if role_sex != {"父": "男", "母": "女"}.get(role):
            return skip("untyped_parent")

    target = names[len(line)]
    extra = details(g, units, target, names[-1] if "daughter" in needs else "", needs)
    if extra is None:
        return skip("unverified_field")
    labels = names.copy()
    aliases = []
    for change in g.changes:
        if change["rule"] == "royal_alias" and change["b"] in ids[1:len(line)]:
            idx = ids.index(change["b"])
            alias = change["names"][0]
            if any(alias in g.verses[u] for u in units):
                labels[idx] += f"（又名{alias}）"
                aliases.extend(g.identity[change["b"]])
    text = "".join(f"{labels[i]}的{role}親是{labels[i+1]}。" for i, role in enumerate(line))
    if label and len(line) > 1:
        text += f"所以{names[0]}的{label}是{target}。"
    if "status" in extra:
        text += f"{target}是{extra['status']}。"
    if "tribe" in extra:
        text += f"{target}是{extra['tribe']}支派的人。"
    if "place" in extra:
        place, via_parent = extra["place"]
        text += (f"經文稱她為「{place}人{extra['daughter']}的女兒」，可據此推知她的家鄉是{place}。"
                 if via_parent else f"{target}是{place}人。")
    if "daughter" in extra:
        text += f"{target}是{extra['daughter']}的女兒。"
    return answer(text, ordered(anchors, units, aliases), "relative", relation=label, target=target, **extra)


def pair(solver, q, src, card):
    g = solver.g
    ids, kinds = card["ids"], card["kinds"]
    units = ordered(card["units"], card.get("anchor_units", ()))
    a, b = ids[0], ids[-1]
    left, right = card["names"][0], card["names"][-1]
    parts = re.split("[？?]", q.rstrip("？?。"))
    if len(parts) > 1 and not (len(parts) == 2 and re.fullmatch("(請指出)?誰是祖父、誰是孫子", parts[1])
                                and kinds in ("UU", "DD")):
        return skip("extra_question")
    if not re.search("[什甚]麼(?:親屬關係|人|關係)$", parts[0]):
        return skip("unsupported_pair")
    member = card.get("member")
    stated = solver.names(q)
    if member:
        proof = group_proof(solver, card, q, src)
        if not proof or proof[0] != member or not set(proof[1]) <= set(units):
            return skip("unverified_group")
        left += "和" + g.name(member)
    elif not {g.name(a), g.name(b)} <= stated:
        return skip("implicit_subject")
    if kinds in ("UU", "DD"):
        if kinds == "DD":
            left, right = right, left
            ids = ids[::-1]
        term = describe(g, ids, "UU")
        if term not in ("祖父", "祖母") or g.sex.get(ids[0]) != "男":
            return skip("untyped_parent")
        if "孫子" in q and term != "祖父":
            return skip("conflicting_roles")
        father = g.name(ids[1])
        text = f"{left}的父親是{father}，{right}是{father}的{'父親' if term == '祖父' else '母親'}。"
        text += f"因此{right}是{left}的{term}，{left}是{right}的孫子。"
    elif kinds in ("UBD", "UUDD") and describe(g, ids, kinds) in ("堂兄弟", "表兄弟"):
        term = describe(g, ids, kinds)
        parents = [g.name(ids[i]) for i in (1, -2)]
        roles = ["父親" if g.sex.get(ids[i]) == "男" else "母親" for i in (1, -2)]
        if any(p not in g.sex for p in (ids[1], ids[-2])):
            return skip("untyped_parent")
        text = (f"{left}的{roles[0]}是{parents[0]}，{right}的{roles[1]}是{parents[1]}。"
                f"{parents[0]}與{parents[1]}是手足，因此{left}與{right}是{term}。")
    elif kinds in ("BD", "UDD", "UB", "UUD"):
        if kinds in ("UB", "UUD"):
            left, right = right, left
            ids = ids[::-1]
        if g.sex.get(ids[0]) != "男" or g.sex.get(ids[-2]) != "男":
            return skip("untyped_parent")
        father = g.name(ids[-2])
        term = "父親的兄弟"
        title = "伯父或叔父"
        if len(ids) == 4 and any(g.name(ids[1]) + "的長子" + father in g.verses[u] for u in units):
            title = "叔父"
        if g.name(ids[0]) == g.name(ids[-1]):
            children = []
            for pid in (ids[0], ids[-1]):
                found = [g.name(p) for d, p, edge in g.adj[pid] if d == "D"
                         and g.name(p) in stated and set(edge.units) & set(units)]
                if not found:
                    return skip("ambiguous_homonym")
                children.append(found[0])
            if children[0] == children[1]:
                return skip("ambiguous_homonym")
            left, right = (f"{g.name(ids[0])}（{c}的父親）" for c in children)
        text = f"{right}的父親是{father}。{left}與{father}是兄弟，所以{left}是{right}的{title}。"
    elif kinds == "UD" and g.sex.get(a) == g.sex.get(b) == "男":
        term = "兄弟"
        text = f"{left}和{right}都是{g.name(ids[1])}的兒子，可推得兩人是兄弟。"
    elif kinds == "SD" and any(x["rule"] == "other_spouse" and x["a"] == ids[1] and x["b"] == a
                               for x in g.changes):
        mothers = [p for p in g.parents(b) if g.sex.get(p) == "女" and p != a and
                   set(g.edges[p, b, "P"].units) & set(units)]
        if len(mothers) != 1 or g.sex.get(ids[1]) != "男":
            return skip("unknown_mother")
        term = "父親的另一位妻子"
        text = f"{right}的父親是{g.name(ids[1])}，母親是{g.name(mothers[0])}。{left}是{right}{term}。"
    else:
        return skip("unsupported_pair")
    return answer(text, units, "pair", left=left, right=right, relation=term)


def verify(solver, q, src, reading, card):
    if not card["full"]:
        return skip(card["status"])
    if STOP.search(q):
        return skip("extra_question")
    g = solver.g
    ids = card["ids"]
    if (len(set(ids)) != len(ids) or len(ids) != len(card["kinds"]) + 1
            or any(g.people[p]["kin_conflict"] for p in ids)):
        return skip("conflict")
    plan = decide(q, reading, solver.names)
    if not plan:
        return skip("intent")
    chapter = chapter_in(q)
    units = card["units"]
    if any(u not in g.verses or (chapter and not in_chapter(chapter, u))
           for u in ordered(units, card.get("anchor_units", ()))):
        return skip("bad_citation")
    for a, b, step in zip(ids, ids[1:], card["kinds"]):
        edges = g.siblings(a).get(b, []) if step == "B" else [
            e for d, p, e in g.adj[a] if d == step and p == b]
        if not edges or any(not set(e.units).intersection(units) or
                            (e in g.patched and not set(e.units) <= set(units)) for e in edges):
            return skip("unverified_path")
    if plan[0] == "pair":
        return pair(solver, q, src, card)
    return relative(solver, q, src, card, plan[3])
