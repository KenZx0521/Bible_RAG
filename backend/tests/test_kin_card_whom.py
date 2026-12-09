"""Whom a name means on the kinship card, and the pairs whose relation the card leaves unsaid."""

import pytest

from test_kin_card import ABE, ISAAC, JACOB, JOSEPH1, JOSEPH2, LEXICON, _build, _edge, _graph, _johns, _path, _person
from test_kin_card import _pool_with
from test_kin_card_read import JOSEPH3, NAHOR, TERAH, TERAH_OF_LUKE, _labelled, _read
from utils.kg import kin_card, kin_people
from utils.kg.kin_cues import Cue
from utils.kg.kin_people import Named

REBEKAH, LABAN, RACHEL, LEAH, REUBEN, MILCAH = "e000301", "e000302", "e000305", "e000303", "e000306", "e000120"
OF_JACOB = ("gen.30.24", "gen.35.24", "gen.37.2")


# --- the verse that holds a person ------------------------------------------------------------------

@pytest.mark.parametrize("verse, who", [
    ("mat.1.15", []), ("mat.1.16", [JOSEPH1]), ("mat.1.17", []), ("mat.1.18", [JOSEPH2]),
    ("mat.1.19", [JOSEPH2]), ("mat.1.20", []), ("mat.1.14-15", []), ("mat.1.16-17", [JOSEPH1]),
    ("mat.1.17-18", [JOSEPH2]), ("mat.1.16-18", [JOSEPH1, JOSEPH2]), ("mat.1.20-21", [])])
def test_a_verse_holds_only_the_people_whose_units_reach_it(verse, who):
    """Luke 3 has four 約瑟 a verse or two apart: the chapter says nothing of which."""
    people = [kin_people._person(_person(JOSEPH1, "約瑟", 100, ("mat.1.16",))),
              kin_people._person(_person(JOSEPH2, "約瑟", 5, ("mat.1.18-19",)))]

    assert [p.id for p in kin_people.held(people, verse)] == who


# --- records listed apart ---------------------------------------------------------------------------

def test_records_under_the_same_father_and_mother_are_listed_apart():
    parents = [(NAHOR, "拿鶴", "P", ["gen.11.24"]), (MILCAH, "密迦", "M", ["gen.11.24"])]
    one = kin_people._person(_person(TERAH, "他拉", parents=parents))
    other = kin_people._person(_person(TERAH_OF_LUKE, "他拉", parents=parents))

    assert kin_people.listed_apart(one, other, {})


def test_parents_of_other_names_under_one_grandparents_name_are_not_one_person():
    one = kin_people._person(_person(TERAH, "他拉", parents=[("e000130", "甲", "P", ["gen.11.24"])]))
    other = kin_people._person(_person(TERAH_OF_LUKE, "他拉", parents=[("e000131", "乙", "P", ["luk.3.34"])]))

    assert not kin_people.listed_apart(one, other, {"e000130": frozenset({"西鹿"}), "e000131": frozenset({"西鹿"})})


@pytest.mark.parametrize("name", ["木匠約瑟", "約瑟夫"])
def test_a_name_that_only_holds_a_lexicon_name_is_not_that_name(name):
    assert kin_people.end_of_name(name, LEXICON).lookups == (name,)


# --- one person and the edge asked for --------------------------------------------------------------

def _three_josephs(monkeypatch):
    """The most mentioned has no parents on record, so no one is his rival; two others have other fathers."""
    return _graph(monkeypatch, kin_persons=[
        _person(JOSEPH1, "約瑟", 100, ("mat.1.16",)),
        _person(JOSEPH2, "約瑟", 5, OF_JACOB, parents=[(JACOB, "雅各", "P", ["gen.30.24"])]),
        _person(JOSEPH3, "約瑟", 3, ("luk.3.24",), parents=[(ISAAC, "以撒", "P", ["luk.3.24"])])],
        kin_up=[_path(_edge(JACOB, "PARENT_OF", JOSEPH2, "P", "gen.30.24"), start=JOSEPH2)])


def test_those_left_with_the_edge_asked_for_are_not_settled_by_having_it(monkeypatch):
    graph = _three_josephs(monkeypatch)

    card = _read([Named("約瑟")], Cue(up=1))

    assert card.skip_reason == kin_card.NO_PERSON and graph.names() == ["kin_persons"]


def test_the_pool_does_not_settle_those_left_with_the_edge_asked_for(monkeypatch):
    graph = _three_josephs(monkeypatch)

    card = _read([Named("約瑟")], Cue(up=1), pool=_pool_with(*OF_JACOB))

    assert card.skip_reason == kin_card.NO_PERSON and graph.names() == ["kin_persons"]


# --- what is written before the name ----------------------------------------------------------------

@pytest.mark.parametrize("question", ["在那裏作木匠的約翰的父親是誰", "那位作先知的約翰的父親是誰"])
def test_the_rule_reads_no_one_of_a_shared_name_after_a_description(monkeypatch, question):
    """As r14 reads it: without the reading step the card of such a question is what it was."""
    graph = _graph(monkeypatch, kin_persons=_johns(), kin_up=[_path(_edge(ABE, "PARENT_OF", JACOB, "P", "luk.3.2"))])

    card = _build(question)

    assert card.skip_reason == kin_card.NO_PERSON and graph.names() == ["kin_persons"]


def _josephs():
    return [_person(JOSEPH1, "約瑟", 100, ("gen.30.24",)), _person(JOSEPH2, "約瑟", 5, ("mat.1.16",))]


def test_a_description_before_a_written_name_with_no_verse_reads_no_one(monkeypatch):
    graph = _graph(monkeypatch, kin_persons=[*_josephs(), _person(JACOB, "雅各", 50)],
                   kin_pair_hops=[{"x": JOSEPH1, "y": JACOB, "hops": 1}],
                   kin_path=[_path(_edge(JACOB, "PARENT_OF", JOSEPH1, "P", "gen.30.24"), start=JOSEPH1)])

    card = _read([Named("約瑟"), Named("雅各")], question="在那裏作木匠的約瑟和雅各是什麼親屬關係")

    assert card.skip_reason == kin_card.NO_PERSON and graph.names() == ["kin_persons"]


def test_a_name_earlier_in_the_question_is_not_a_name_right_before(monkeypatch):
    """以撒家裏作木匠的約瑟: 以撒 does not stand right before 的, so the verse still says who is meant."""
    graph = _graph(monkeypatch, kin_persons=[*_josephs(), _person(ABE, "亞伯拉罕", 50)],
                   kin_path=[_path(_edge(ABE, "PARENT_OF", JOSEPH2, "P", "mat.1.16"), start=JOSEPH2)])

    card = _read([Named("約瑟", "mat.1.16"), Named("亞伯拉罕")], question="以撒家裏作木匠的約瑟和亞伯拉罕是什麼親屬關係")

    assert card.text and graph.calls[1][0] == "kin_path" and graph.calls[1][1]["x"] == JOSEPH2


# --- a pair with a rival ----------------------------------------------------------------------------

def test_a_rival_of_the_second_name_contests_the_pair_too(monkeypatch):
    _graph(monkeypatch, kin_persons=[
        _person(JOSEPH1, "約瑟", 100, ("gen.30.24",), parents=[(ABE, "亞伯拉罕", "P", ["gen.30.24"])]),
        _person(JOSEPH2, "約瑟", 5, ("mat.1.16",), parents=[(ISAAC, "以撒", "P", ["mat.1.16"])]),
        _person(JACOB, "雅各", 50)],
        kin_pair_hops=[{"x": JACOB, "y": JOSEPH2, "hops": 1}, {"x": JACOB, "y": JOSEPH1, "hops": 3}],
        kin_path=[_path(_edge(JACOB, "PARENT_OF", JOSEPH2, "P", "mat.1.16"), start=JACOB)])

    card = _read([Named("雅各"), Named("約瑟")])

    assert "路徑：" in card.text and "結論：" not in card.text


# --- a path lineal but for a marriage ---------------------------------------------------------------

# 利百加 - 以撒 (spouse) -> 雅各 -> 約瑟: the graph holds no 利百加 -> 雅各
BY_HER_HUSBAND = _labelled([(REBEKAH, "利百加"), (ISAAC, "以撒"), (JACOB, "雅各"), (JOSEPH1, "約瑟")],
                           _edge(ISAAC, "SPOUSE_OF", REBEKAH, "", "gen.25.20"),
                           _edge(ISAAC, "PARENT_OF", JACOB, "P", "1ch.1.34"),
                           _edge(JACOB, "PARENT_OF", JOSEPH1, "P", "gen.46.19"))
BY_HER_BROTHER = _labelled([(REBEKAH, "利百加"), (LABAN, "拉班"), (RACHEL, "拉結"), (JOSEPH1, "約瑟")],
                           _edge(REBEKAH, "SIBLING_OF", LABAN, "", "gen.24.29"),
                           _edge(LABAN, "PARENT_OF", RACHEL, "P", "gen.29.10"),
                           _edge(RACHEL, "PARENT_OF", JOSEPH1, "P", "gen.30.25"))
# 利亞 and 約瑟: an aunt by blood, and by his father a stepmother, which is no line of descent
AUNT = _labelled([(LEAH, "利亞"), (LABAN, "拉班"), (RACHEL, "拉結"), (JOSEPH1, "約瑟")],
                 _edge(LABAN, "PARENT_OF", LEAH, "P", "gen.29.16"), _edge(LABAN, "PARENT_OF", RACHEL, "P", "gen.29.10"),
                 _edge(RACHEL, "PARENT_OF", JOSEPH1, "P", "gen.30.25"))
STEPMOTHER = _labelled([(LEAH, "利亞"), (REUBEN, "呂便"), (JACOB, "雅各"), (JOSEPH1, "約瑟")],
                       _edge(LEAH, "PARENT_OF", REUBEN, "M", "gen.29.32"),
                       _edge(JACOB, "PARENT_OF", REUBEN, "P", "gen.35.23"),
                       _edge(JACOB, "PARENT_OF", JOSEPH1, "P", "gen.46.19"))


def _described_pair(monkeypatch, first, label, *paths):
    _graph(monkeypatch, kin_persons=[_person(first, label, units=("gen.1.1",)), _person(JOSEPH1, "約瑟", units=("gen.1.1",))],
           kin_path=list(paths))
    return _read([Named(label, "gen.1.1"), Named("約瑟", "gen.1.1")], question="那位婦人和那位被賣的人是什麼關係").text


def test_a_path_lineal_but_for_a_marriage_leaves_the_pair_without_a_conclusion(monkeypatch):
    """His grandmother, for all the card knows; the other path alone would call her a great-aunt."""
    text = _described_pair(monkeypatch, REBEKAH, "利百加", BY_HER_HUSBAND, BY_HER_BROTHER)

    assert text.count("路徑：") == 2 and "結論：" not in text


def test_a_marriage_that_is_no_line_of_descent_leaves_the_blood_relation_concluded(monkeypatch):
    text = _described_pair(monkeypatch, LEAH, "利亞", AUNT, STEPMOTHER)

    assert text.count("路徑：") == 2 and "利亞 是 約瑟 的父母的兄弟姊妹" in text


# --- a verse no record of the name holds ------------------------------------------------------------

NOTE = "「約瑟」在親屬資料中只有一筆，路加福音 3:23 不在這一筆整理到的經文裡；是不是同一個人，請依經文判斷。"
OF_JACOB_VERSE = [{"id": "ps:luk.3.23", "start_key": "luk.3.23", "content": "**23** 人以為他是約瑟的兒子；約瑟是雅各的兒子。"}]
OF_NO_KIN_VERSE = [{"id": "ps:luk.3.23", "start_key": "luk.3.23", "content": "**23** 人以為他是約瑟的兒子。"}]
FATHER = _edge(JACOB, "PARENT_OF", JOSEPH2, "P", "mat.1.16")


def _one_joseph(monkeypatch, start=JOSEPH2, **more):
    return _graph(monkeypatch, kin_persons=[_person(JOSEPH2, "約瑟", 5, ("mat.1.16",)), _person(JACOB, "雅各", 50)],
                  kin_path=[_path(FATHER, start=start)], **more)


def _lines(card):
    return card.text.split("\n")


def test_the_second_of_a_pair_borne_out_by_the_name_alone_is_not_concluded(monkeypatch):
    _one_joseph(monkeypatch, start=JACOB)

    lines = _lines(_read([Named("雅各"), Named("約瑟", "luk.3.23")], question="雅各和那位木匠是什麼關係"))

    assert lines[1] == NOTE and lines[2].startswith("路徑：") and not any(line.startswith("結論：") for line in lines)


def test_two_people_borne_out_by_their_names_alone_are_each_noted(monkeypatch):
    _one_joseph(monkeypatch)

    lines = _lines(_read([Named("約瑟", "luk.3.23"), Named("雅各", "luk.3.34")], question="那位木匠和那位族長是什麼關係"))

    assert lines[1] == NOTE and lines[2].startswith("「雅各」在親屬資料中只有一筆，路加福音 3:34")
    assert lines[3].startswith("路徑：") and not any(line.startswith("結論：") for line in lines)


@pytest.mark.parametrize("verse, concluded, noted", [
    ("luk.3.23", False, True), ("mat.1.16", True, False), (None, False, False)])
def test_a_written_name_is_borne_out_by_its_verse_as_a_described_one_is(monkeypatch, verse, concluded, noted):
    """以斯帖記的亞哈隨魯王和大流士: the question writes the name, and the verse read for it is not the record's.
    With no verse for it, the reading step said no more than the name: the path, and no conclusion."""
    _one_joseph(monkeypatch, start=JACOB)

    text = _read([Named("雅各", "gen.1.1"), Named("約瑟", verse)], question="那位族長和木匠約瑟是什麼關係").text

    assert ("結論：" in text) is concluded and (NOTE in text) is noted and "路徑：" in text


@pytest.mark.parametrize("question", ["那位族長和約瑟是什麼關係", "那位族長和木匠約瑟是什麼關係", "約瑟和那位族長是什麼關係"])
def test_a_verse_for_one_of_the_two_is_not_enough_to_conclude(monkeypatch, question):
    """The other name's verse does not say which 約瑟: the shortest path took one, and that is all the card knows."""
    _one_joseph(monkeypatch, start=JACOB)

    text = _read([Named("雅各", "gen.1.1"), Named("約瑟")], question=question).text

    assert "路徑：" in text and "結論：" not in text and "只有一筆" not in text


def test_a_verse_that_writes_kin_of_the_one_record_bears_it_out(monkeypatch):
    """亞倫 and 摩西 at Acts 7:40, 米利暗 beside them at Numbers 12:1: the record does not hold the verse, and the
    verse writes someone the graph has next to it."""
    graph = _one_joseph(monkeypatch, kin_near=[_path(FATHER, start=JOSEPH2)])

    text = _read([Named("約瑟", "luk.3.23"), Named("雅各", "gen.1.1")], pool=OF_JACOB_VERSE,
                 question="那位木匠和那位族長是什麼關係").text

    assert "結論：" in text and "只有一筆" not in text and graph.names() == ["kin_persons", "kin_near", "kin_path"]


@pytest.mark.parametrize("pool, near", [
    (OF_NO_KIN_VERSE, [_path(FATHER, start=JOSEPH2)]),      # the verse writes none of his kin
    (OF_JACOB_VERSE, []),                                   # the graph has no one next to him
    ([], [_path(FATHER, start=JOSEPH2)])])                  # the verse is not among the passages
def test_a_verse_that_writes_no_kin_of_the_record_does_not_bear_it_out(monkeypatch, pool, near):
    _one_joseph(monkeypatch, kin_near=near)

    lines = _lines(_read([Named("約瑟", "luk.3.23"), Named("雅各")], pool=pool, question="那位木匠和雅各是什麼關係"))

    assert lines[1] == NOTE and not any(line.startswith("結論：") for line in lines)


def test_a_word_of_the_verse_that_is_also_a_one_character_name_of_his_kin_bears_no_one_out(monkeypatch):
    """但, a son of 雅各, is also how thousands of verses begin: the lexicon reads no such name, and the bare
    character is not looked for."""
    dan = "e000008"
    _one_joseph(monkeypatch, kin_near=[
        _labelled([(JOSEPH2, "約瑟"), (dan, "但")], _edge(JOSEPH2, "SIBLING_OF", dan, "", "gen.35.25"))])
    pool = [{"id": "ps:luk.3.23", "start_key": "luk.3.23", "content": "**23** 但眾人以為他是約瑟的兒子。"}]

    lines = _lines(_read([Named("約瑟", "luk.3.23"), Named("雅各")], pool=pool, question="那位木匠和雅各是什麼關係"))

    assert lines[1] == NOTE and not any(line.startswith("結論：") for line in lines)


@pytest.mark.parametrize("units, concluded", [(("gen.35.23",), False), (("gen.35.23", "luk.3.23"), True)])
def test_a_namesake_of_his_kin_bears_no_one_out_unless_the_kin_holds_the_verse(monkeypatch, units, concluded):
    """亞散尼的兒子耶書亞 beside 甲篾 at Nehemiah 10:9: the 耶書亞 the graph has as the son of 甲篾 is one of
    seven, and the verse is another's."""
    judah, other = "e000011", "e000012"
    people = [_person(JOSEPH2, "約瑟", 5, ("mat.1.16",)), _person(JACOB, "雅各", 50),
              _person(judah, "猶大", 9, units), _person(other, "猶大", 3, ("luk.3.30",))]
    graph = _graph(monkeypatch, kin_persons=lambda asked: [p for p in people if p["surface"] in asked["surfaces"]],
                   kin_near=[_labelled([(JOSEPH2, "約瑟"), (judah, "猶大")],
                                       _edge(JOSEPH2, "SIBLING_OF", judah, "", "gen.35.23"))],
                   kin_path=[_path(FATHER, start=JOSEPH2)])
    pool = [{"id": "ps:luk.3.23", "start_key": "luk.3.23", "content": "**23** 人以為他是約瑟的兒子，猶大也在那裏。"}]

    text = _read([Named("約瑟", "luk.3.23"), Named("雅各", "gen.1.1")], pool=pool,
                 question="那位木匠和那位族長是什麼關係").text

    assert ("結論：" in text) is concluded and (NOTE in text) is not concluded
    assert graph.names() == ["kin_persons", "kin_near", "kin_persons", "kin_path"]


def test_a_written_name_of_several_records_none_holding_its_verse_is_noted_and_not_concluded(monkeypatch):
    _graph(monkeypatch, kin_persons=[*_josephs(), _person(JACOB, "雅各", 50)],
           kin_pair_hops=[{"x": JACOB, "y": JOSEPH2, "hops": 1}], kin_path=[_path(FATHER, start=JACOB)])

    lines = _lines(_read([Named("雅各"), Named("約瑟", "luk.3.23")], question="雅各和約瑟是什麼關係"))

    assert "「約瑟」在親屬資料中的 2 筆，整理到的經文都不含 路加福音 3:23；是不是其中一人，請依經文判斷。" in lines
    assert any(line.startswith("路徑：") for line in lines) and not any(line.startswith("結論：") for line in lines)


def test_one_written_person_whose_verse_the_record_does_not_hold_gets_no_card(monkeypatch):
    """立以斯帖為王后的亞哈隨魯王，他的兒子是誰: no path to another is listed for the passages to check."""
    graph = _graph(monkeypatch, kin_persons=[_person(JOSEPH2, "約瑟", 5, ("mat.1.16",), [(JACOB, "雅各", "P", ["mat.1.16"])])],
                   kin_up=[_path(FATHER, start=JOSEPH2)])

    card = _read([Named("約瑟", "luk.3.23")], Cue(up=1), question="那位作木匠、名叫約瑟的人，他的父親是誰")

    assert card.skip_reason == kin_card.UNHELD and graph.names() == ["kin_persons"]
