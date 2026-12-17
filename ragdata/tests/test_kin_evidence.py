"""Public evidence operations using hand-written token spans, without a store."""
from kin_fixture import make_corpus
from ragdata.kg.kin_evidence import Role, explicit_roles, named_claims, son_lists
from ragdata.kg.kin_extract import extract


def person(name, *units):
    return dict(surfaces=[name], mention_units=units, kin_conflict=False)


def test_a_son_does_not_prove_the_parent_is_male():
    u = "1ch.6.44"
    c = make_corpus((u, "基示是亞伯底的兒子。", ["基示", "亞伯底"]))
    people = {"a": person("亞伯底", u), "b": person("基示", u)}
    edge = {("a", "PARENT_OF", "b"): (u,)}
    assert explicit_roles(c, extract(c), people, edge) == {"b": Role("男", (u,))}


def test_unbound_or_ambiguous_mentions_cannot_transfer_a_role():
    u = "1ch.6.44"
    c = make_corpus((u, "基示是亞伯底的兒子。", ["基示", "亞伯底"]))
    people = {"a": person("亞伯底", u), "b": person("基示", u)}
    assert not explicit_roles(c, extract(c), people, {("a", "PARENT_OF", "b"): ("1ch.6.45",)})
    edge = {("a", "PARENT_OF", "b"): (u,)}
    people["c"] = person("基示", u)
    assert not explicit_roles(c, extract(c), people, edge)
    del people["c"]
    people["a"]["kin_conflict"] = True
    assert not explicit_roles(c, extract(c), people, edge)


def test_inconsistent_role_evidence_is_dropped():
    u, v = "gen.1.1", "gen.1.2"
    c = make_corpus((u, "甲乙的兒子是丙丁。", ["甲乙", "丙丁"]),
                    (v, "甲乙的女兒是丙丁。", ["甲乙", "丙丁"]))
    people = {"a": person("甲乙", u, v), "b": person("丙丁", u, v)}
    rows = extract(c)
    edge = {("a", "PARENT_OF", "b"): (u, v)}
    assert len({r.unit for r in rows}) == 2
    assert not explicit_roles(c, rows, people, edge)


def test_list_stops_before_next_clause():
    u = "1ch.2.9"
    c = make_corpus((u, "希斯崙所生的兒子是耶拉篾、蘭、基路拜。甲乙回家。", ["希斯崙", "耶拉篾", "蘭", "基路拜", "甲乙"]))
    assert list(son_lists(c)) == [(u, "希斯崙", name) for name in ("耶拉篾", "蘭", "基路拜")]


def test_title_before_the_real_son_is_not_the_son():
    c = make_corpus(("jos.17.1", "至於瑪拿西的長子基列之父瑪吉，因為是勇士。", ["瑪拿西", "基列", "瑪吉"]))
    assert not list(named_claims(c))


def test_actual_groom_not_the_intended_recipient():
    c = make_corpus(("1sa.18.19", "掃羅的女兒米拉到了當給大衛的時候，掃羅卻給了米何拉人亞得列為妻。",
                     ["掃羅", "米拉", "大衛", "掃羅", "米何拉", "亞得列"]))
    assert [(r.head, r.tail, r.relation) for r in named_claims(c)] == [("米拉", "亞得列", "S")]
