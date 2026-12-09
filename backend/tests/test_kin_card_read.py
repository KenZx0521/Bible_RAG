"""The kinship card of the people the reading step named, and the conclusion line of a path."""

import asyncio

import pytest

from database import neo4j_db
from ragcommon import routing
from ragcommon.tests.lexicon_doc import document, name
from router_fakes import BOOK_TERMS
from test_kin_card import (ABE, ESAU, ISAAC, JACOB, JOSEPH1, JOSEPH2, LEXICON, SARAH, UP, _build, _edge, _graph,
                           _path, _person, _pool_with)
from utils.kg import kin_card, kin_people
from utils.kg.kin_cues import SPOUSE_FIRST, Cue
from utils.kg.kin_people import Named

GRANDSON = "結論：依上列關係，亞伯拉罕 是 雅各 的祖父母或外祖父母；雅各 是 亞伯拉罕 的孫輩（往下第 2 代）。"
TWO_UP = _path(UP["isaac"], UP["abe"], start=JACOB)


TERAH, TERAH_OF_LUKE, NAHOR, NAHOR_OF_LUKE, HARAN = "e000101", "e000102", "e000103", "e000104", "e000105"
JOSEPH3, JACOB_OF_MATTHEW = "e000008", "e000009"


def _read(named, cue=None, maternal=False, pool=(), question=None):
    """The card of a reading. A name with no verse is one the question wrote (the reading step keeps no
    other), so unless a test gives the question, it writes just those names."""
    if question is None:
        question = "，".join(n.surface for n in named if n.unit is None)
    return asyncio.run(kin_card.build_read(question, named, cue, maternal, list(pool), LEXICON, "b1"))


def _concluded(question):
    return asyncio.run(kin_card.build(question, [], LEXICON, "b1", True))


def _lexicon_with_an_alias():
    """As the build's lexicon is: 流便 an older spelling of 呂便; 亞伯蘭 and 亞伯拉罕 two names of their own."""
    return routing.parse_lexicon(document(
        names=[name("呂便", "nm:5d0000000001", "Person"), name("雅各", "nm:5d0000000002", "Person"),
               name("以撒", "nm:5d0000000003", "Person"), name("亞伯拉罕", "nm:5d0000000004", "Person"),
               name("亞伯蘭", "nm:5d0000000005", "Person")],
        aliases=[name("流便", "nm:5d0000000001", "Person", label="呂便", kind="alias")],
        books=[*BOOK_TERMS]))


def _labelled(nodes, *edges):
    """A path through nodes the shared LABELS do not hold."""
    return {"nodes": [list(n) for n in nodes], "edges": list(edges), "hops": len(edges)}


def _two(monkeypatch, **answers):
    return _graph(monkeypatch, kin_persons=[_person(JACOB, "雅各"), _person(ABE, "亞伯拉罕")], **answers)


# each of the two read with a verse its record holds: a name read with no verse concludes nothing
PAIR = [Named("雅各", "gen.1.1"), Named("亞伯拉罕", "gen.1.1")]


# --- the conclusion line ------------------------------------------------------------------------

def test_a_path_ends_in_what_it_makes_its_two_ends(monkeypatch):
    _two(monkeypatch, kin_path=[TWO_UP])

    lines = _read(PAIR).text.split("\n")

    assert lines[1].startswith("路徑：") and lines[2].startswith(GRANDSON)
    assert "資料沒有記載" in lines[2]


def test_the_same_conclusion_is_said_once(monkeypatch):
    _graph(monkeypatch, kin_persons=[_person(JACOB, "雅各"), _person(ABE, "亞伯拉罕")],
           kin_path=[TWO_UP, _path(UP["isaac"], _edge(ABE, "PARENT_OF", ISAAC, "P", "1ch.1.34"), start=JACOB)])

    text = _read(PAIR).text

    assert text.count("路徑：") == 2 and text.count("結論：") == 1


def test_the_rules_card_concludes_only_when_asked_to(monkeypatch):
    _two(monkeypatch, kin_path=[TWO_UP])
    plain = _build("雅各和亞伯拉罕是什麼關係")
    _two(monkeypatch, kin_path=[TWO_UP])
    concluded = _concluded("雅各和亞伯拉罕是什麼關係")

    assert "結論：" not in plain.text and GRANDSON in concluded.text
    assert plain.read_by == concluded.read_by == kin_card.RULE


def test_the_rules_card_does_not_conclude_when_the_question_asks_of_a_relative_of_one_of_the_two(monkeypatch):
    """雅各的父親和亞伯拉罕: the path joins 雅各 and 亞伯拉罕, and that pair is not the one asked about."""
    _two(monkeypatch, kin_path=[TWO_UP], kin_up=[_path(UP["isaac"], start=JACOB)])

    card = _concluded("雅各的父親和亞伯拉罕是什麼關係")

    assert "路徑：" in card.text and "以撒 是 雅各 的父母之一" in card.text and "結論：" not in card.text


def test_the_rules_card_does_not_conclude_for_three_names(monkeypatch):
    """Its paths are of every two of them, and which two are asked about it cannot tell."""
    _graph(monkeypatch, kin_persons=[_person(JACOB, "雅各"), _person(ABE, "亞伯拉罕"), _person(ISAAC, "以撒")],
           kin_path=[TWO_UP])

    card = _concluded("亞伯拉罕、以撒和雅各是什麼關係")

    assert "路徑：" in card.text and "結論：" not in card.text


def test_of_two_paths_that_take_the_same_steps_the_one_that_knows_the_mother_speaks(monkeypatch):
    by_mother = _path(_edge(SARAH, "PARENT_OF", JACOB, "M", "gen.25.21"), _edge(ABE, "PARENT_OF", SARAH, "P", "gen.20.12"),
                      start=JACOB)
    _two(monkeypatch, kin_path=[TWO_UP, by_mother])

    text = _read(PAIR).text

    assert text.count("路徑：") == 2 and text.count("結論：") == 1
    assert "亞伯拉罕 是 雅各 的外祖父或外祖母" in text


# --- two records that may be one person -------------------------------------------------------------

# two records of 以撒 with 撒拉 between them: read as it stands, 雅各 and 亞伯拉罕 are cousins
SPLIT = _labelled([(JACOB, "雅各"), (ISAAC, "以撒"), (SARAH, "撒拉"), ("e000201", "以撒"), (ABE, "亞伯拉罕")],
                  UP["isaac"], UP["sarah"], _edge(SARAH, "PARENT_OF", "e000201", "M", "luk.3.34"),
                  _edge("e000201", "PARENT_OF", ABE, "P", "luk.3.34"))


@pytest.mark.parametrize("labels, split", [
    (["他拉", "拿鶴", "他拉"], True), (["西門", "約拿", "西門‧彼得"], True),
    (["雅各", "以撒", "亞伯拉罕"], False), (["西門", "西緬"], False),
    (["巴拉但", "米羅達‧巴拉但"], False), (["雅各", "以撒", "以撒", "亞伯拉罕"], False)])     # joined by an edge: two people
def test_a_path_through_two_records_of_one_name_is_split(labels, split):
    path = kin_card._Path(tuple((f"e{i}", label) for i, label in enumerate(labels)), ())

    assert kin_card._split(path) is split


def test_the_fixture_of_a_split_path_would_conclude_if_it_were_whole():
    steps = kin_card.kin_terms.steps_of(JACOB, [tuple(e[:4]) for e in SPLIT["edges"]])

    assert "堂、表兄弟姊妹" in kin_card.kin_terms.conclusion("雅各", "亞伯拉罕", steps)


def test_the_rules_card_keeps_a_split_path_and_concludes_nothing_from_it(monkeypatch):
    _two(monkeypatch, kin_path=[SPLIT])

    card = _concluded("雅各和亞伯拉罕是什麼關係")

    assert "路徑：" in card.text and "結論：" not in card.text


def test_the_read_card_drops_a_split_path(monkeypatch):
    _two(monkeypatch, kin_path=[SPLIT, TWO_UP])

    card = _read(PAIR)

    assert card.text.count("路徑：") == 1 and GRANDSON in card.text and "luk.3.34" not in card.evidence


def test_the_read_card_with_only_split_paths_is_no_card(monkeypatch):
    _two(monkeypatch, kin_path=[SPLIT])

    assert _read(PAIR).skip_reason == kin_card.NO_EDGE


# --- two people ---------------------------------------------------------------------------------

def test_two_named_people_ask_for_the_path_between_them(monkeypatch):
    graph = _two(monkeypatch, kin_path=[TWO_UP])

    card = _read(PAIR)

    assert graph.names() == ["kin_persons", "kin_path"]
    assert (graph.calls[1][1]["x"], graph.calls[1][1]["y"]) == (JACOB, ABE)
    assert card.read_by == kin_card.MODEL and card.hops == 2 and card.persons == (JACOB, ABE)
    assert card.evidence == ("gen.25.26", "gen.21.3") and card.passages == () and card.n_cypher == 2


def test_a_shared_name_goes_to_the_person_its_verse_mentions(monkeypatch):
    graph = _graph(monkeypatch, kin_persons=[
        _person(JOSEPH1, "約瑟", 100, ("gen.30.24",)), _person(JOSEPH2, "約瑟", 5, ("mat.1.16", "mat.1.18")),
        _person(JACOB, "雅各", 50)],
        kin_path=[_path(_edge(JACOB, "PARENT_OF", JOSEPH2, "P", "mat.1.16"), start=JOSEPH2)])

    card = _read([Named("約瑟", "mat.1.18"), Named("雅各")])

    assert graph.names() == ["kin_persons", "kin_path"] and graph.calls[1][1]["x"] == JOSEPH2
    assert "「約瑟」在親屬資料中有 2 筆" in card.text


@pytest.mark.parametrize("units, verse", [
    (("gen.30.24", "gen.37.24"), "gen.37.24"),      # the same book, another chapter
    (("mat.1.18", "luk.1.18"), "luk.1.18")])        # the same chapter and verse, another book
def test_a_verse_is_a_book_a_chapter_and_a_verse(units, verse):
    people = [kin_people._person(_person(JOSEPH1, "約瑟", 100, (units[0],))),
              kin_people._person(_person(JOSEPH2, "約瑟", 5, (units[1],)))]

    assert [p.id for p in kin_people.held(people, verse)] == [JOSEPH2]


def test_a_merged_cited_verse_holds_the_person_its_later_verse_mentions():
    people = [kin_people._person(_person(JOSEPH1, "約瑟", 100, ("gen.30.24",))),
              kin_people._person(_person(JOSEPH2, "約瑟", 5, ("mat.1.19",)))]

    assert [p.id for p in kin_people.held(people, "mat.1.18-19")] == [JOSEPH2]


def test_a_verse_inside_a_merged_unit_pins_the_person(monkeypatch):
    graph = _graph(monkeypatch, kin_persons=[
        _person(JOSEPH1, "約瑟", 100, ("gen.30.24",)), _person(JOSEPH2, "約瑟", 5, ("mat.1.18-19",)),
        _person(JACOB, "雅各", 50)], kin_path=[])

    _read([Named("約瑟", "mat.1.19"), Named("雅各")])

    assert graph.calls[1][1]["x"] == JOSEPH2


def test_a_verse_no_one_mentions_leaves_a_described_name_of_one_record_open_for_a_pair(monkeypatch):
    """以諾 at Jude 14: the one record of the name does not hold the verse. Its path is listed as borne out by
    the name alone and nothing is concluded: 亞哈隨魯 at Esther 2:16 is not the father of 大流士 the Mede."""
    graph = _graph(monkeypatch, kin_persons=[_person(JOSEPH2, "約瑟", 5, ("mat.1.16",)), _person(JACOB, "雅各", 50)],
                   kin_path=[_path(_edge(JACOB, "PARENT_OF", JOSEPH2, "P", "mat.1.16"), start=JOSEPH2)])

    lines = _read([Named("約瑟", "luk.3.23"), Named("雅各")]).text.split("\n")

    assert graph.names() == ["kin_persons", "kin_path"]
    assert lines[1] == "「約瑟」在親屬資料中只有一筆，路加福音 3:23 不在這一筆整理到的經文裡；是不是同一個人，請依經文判斷。"
    assert lines[2].startswith("路徑：") and not any(line.startswith("結論：") for line in lines)


def test_a_described_name_its_verse_holds_is_concluded(monkeypatch):
    _graph(monkeypatch, kin_persons=[_person(JOSEPH2, "約瑟", 5, ("mat.1.16",)), _person(JACOB, "雅各", 50)],
           kin_path=[_path(_edge(JACOB, "PARENT_OF", JOSEPH2, "P", "mat.1.16"), start=JOSEPH2)])

    text = _read([Named("約瑟", "mat.1.16"), Named("雅各", "gen.1.1")]).text

    assert "結論：" in text and "只有一筆" not in text


def test_a_verse_no_one_mentions_leaves_no_one_of_a_described_name_of_several_records(monkeypatch):
    """加略人猶大 at Matthew 26:14, with eight 猶大 to choose from: the nearest of them is someone else. So is
    馬利亞 of John 20:1 beside 耶穌: the nearest 馬利亞 is his mother."""
    graph = _graph(monkeypatch, kin_persons=[
        _person(JOSEPH1, "約瑟", 100, ("gen.30.24",)), _person(JOSEPH2, "約瑟", 5, ("mat.1.16",)),
        _person(JACOB, "雅各", 50)])

    card = _read([Named("約瑟", "luk.3.23"), Named("雅各")])

    assert card.skip_reason == kin_card.UNHELD and graph.names() == ["kin_persons"]


def test_a_verse_no_one_mentions_leaves_a_name_the_question_writes_to_the_shortest_path(monkeypatch):
    """A name the question itself writes is read as the rules read one: everyone of the name, and the path
    to the other chooses."""
    graph = _graph(monkeypatch, kin_persons=[
        _person(JOSEPH1, "約瑟", 100, ("gen.30.24",)), _person(JOSEPH2, "約瑟", 5, ("mat.1.16",)),
        _person(JACOB, "雅各", 50)],
        kin_pair_hops=[{"x": JOSEPH2, "y": JACOB, "hops": 1}, {"x": JOSEPH1, "y": JACOB, "hops": 3}],
        kin_path=[_path(_edge(JACOB, "PARENT_OF", JOSEPH2, "P", "mat.1.16"), start=JOSEPH2)])

    _read([Named("約瑟", "luk.3.23"), Named("雅各")], question="約瑟和雅各是什麼關係")

    assert graph.names() == ["kin_persons", "kin_pair_hops", "kin_path"] and graph.calls[2][1]["x"] == JOSEPH2


def test_a_name_the_question_writes_under_another_spelling_is_still_written():
    lexicon = _lexicon_with_an_alias()
    question = kin_people.read_question("流便和雅各是什麼關係", lexicon)

    assert kin_people.written(question, kin_people.end_of_name("呂便", lexicon)).surface == "流便"
    assert kin_people.written(question, kin_people.end_of_name("以撒", lexicon)) is None


def test_two_names_the_lexicon_holds_apart_are_not_one_name_written():
    """亞伯蘭 is 亞伯拉罕 only to the graph: the reading step is to say the name that is written."""
    lexicon = _lexicon_with_an_alias()
    question = kin_people.read_question("亞伯蘭和雅各是什麼關係", lexicon)

    assert kin_people.written(question, kin_people.end_of_name("亞伯拉罕", lexicon)) is None


def _terahs():
    return [_person(TERAH, "他拉", 40, ("gen.11.26",), parents=[(NAHOR, "拿鶴", "P", ["gen.11.24"])]),
            _person(TERAH_OF_LUKE, "他拉", 2, ("luk.3.34",), parents=[(NAHOR_OF_LUKE, "拿鶴", "P", ["luk.3.34"])]),
            _person(HARAN, "哈蘭", 10)]


def _asked_by_name(people, above, parent):
    """kin_persons for the names read, and for the parents' name when the card looks one generation up."""
    return lambda params: list(above) if params["surfaces"] == [parent] else list(people)


def test_a_record_listed_apart_stays_with_the_one_the_verse_mentions(monkeypatch):
    """他拉 of Luke 3 and 他拉 of Genesis, each a son of a 拿鶴 who is a son of a 西鹿: one man listed apart.
    Pinned to the Luke record alone, 哈蘭 was three hops away and the card called his father his uncle."""
    above = [_person(NAHOR, "拿鶴", parents=[("e000111", "西鹿", "P", ["gen.11.22"])]),
             _person(NAHOR_OF_LUKE, "拿鶴", parents=[("e000112", "西鹿", "P", ["luk.3.35"])])]
    graph = _graph(
        monkeypatch, kin_persons=_asked_by_name(_terahs(), above, "拿鶴"),
        kin_pair_hops=[{"x": TERAH_OF_LUKE, "y": HARAN, "hops": 3}, {"x": TERAH, "y": HARAN, "hops": 1}],
        kin_path=[_labelled([(TERAH, "他拉"), (HARAN, "哈蘭")], _edge(TERAH, "PARENT_OF", HARAN, "P", "gen.11.26"))])

    card = _read([Named("他拉", "luk.3.34"), Named("哈蘭", "gen.1.1")])

    assert graph.names() == ["kin_persons", "kin_persons", "kin_pair_hops", "kin_path"]
    assert sorted(graph.calls[2][1]["pairs"]) == [[TERAH, HARAN], [TERAH_OF_LUKE, HARAN]]
    assert graph.calls[3][1]["x"] == TERAH and "結論：依上列關係，哈蘭 是 他拉 的子女" in card.text


def test_two_records_under_one_parent_are_one_person_listed_apart(monkeypatch):
    people = [_person(TERAH, "他拉", 40, ("gen.11.26",), parents=[(NAHOR, "拿鶴", "P", ["gen.11.24"])]),
              _person(TERAH_OF_LUKE, "他拉", 2, ("luk.3.34",), parents=[(NAHOR, "拿鶴", "P", ["luk.3.34"])]),
              _person(HARAN, "哈蘭", 10)]
    graph = _graph(monkeypatch, kin_persons=_asked_by_name(people, [], "拿鶴"), kin_pair_hops=[])

    _read([Named("他拉", "luk.3.34"), Named("哈蘭")], question="哈蘭")

    assert sorted(graph.calls[2][1]["pairs"]) == [[TERAH, HARAN], [TERAH_OF_LUKE, HARAN]]


def _josephs():
    return [_person(JOSEPH1, "約瑟", 100, ("gen.37.2",), parents=[(JACOB, "雅各", "P", ["gen.30.24"])]),
            _person(JOSEPH2, "約瑟", 5, ("mat.1.16",), parents=[(JACOB_OF_MATTHEW, "雅各", "P", ["mat.1.16"])], spouses=1)]


def test_a_record_whose_parent_only_has_the_same_name_is_another_person(monkeypatch):
    """約瑟 the son of 雅各 is two men; their fathers' fathers are 以撒 and 馬但. Taken for one man listed apart,
    the 約瑟 sold into Egypt, asked about his wife, was given 馬利亞."""
    above = [_person(JACOB, "雅各", parents=[(ISAAC, "以撒", "P", ["gen.25.26"])]),
             _person(JACOB_OF_MATTHEW, "雅各", parents=[("e000113", "馬但", "P", ["mat.1.15"])])]
    graph = _graph(monkeypatch, kin_persons=_asked_by_name(_josephs(), above, "雅各"))

    card = _read([Named("約瑟", "gen.37.2")], Cue(side=("SPOUSE_OF",)))

    assert graph.names() == ["kin_persons", "kin_persons", "kin_side"] and graph.calls[2][1]["x"] == JOSEPH1
    assert card.skip_reason == kin_card.NO_EDGE


def test_parents_of_one_name_with_no_one_known_above_them_do_not_make_one_person(monkeypatch):
    graph = _graph(monkeypatch, kin_persons=_asked_by_name(_josephs(), [], "雅各"))

    _read([Named("約瑟", "gen.37.2")], Cue(side=("SPOUSE_OF",)))

    assert graph.calls[2][1]["x"] == JOSEPH1


def test_a_verse_that_holds_one_person_needs_no_look_above(monkeypatch):
    graph = _graph(monkeypatch, kin_persons=[
        _person(JOSEPH1, "約瑟", 100, ("gen.37.2",), parents=[(JACOB, "雅各", "P", ["gen.30.24"])]),
        _person(JOSEPH2, "約瑟", 5, ("mat.1.16",), parents=[(ISAAC, "以撒", "P", ["mat.1.16"])])])

    _read([Named("約瑟", "gen.37.2")], Cue(up=1))

    assert graph.names() == ["kin_persons", "kin_up"]


def test_of_several_people_a_verse_mentions_only_they_are_left(monkeypatch):
    graph = _graph(monkeypatch, kin_persons=[
        _person(JOSEPH1, "約瑟", 100, ("gen.30.24",), parents=[(ABE, "亞伯拉罕", "P", ["gen.30.24"])]),
        _person(JOSEPH2, "約瑟", 5, ("mat.1.16",), parents=[(ISAAC, "以撒", "P", ["mat.1.16"])]),
        _person(JOSEPH3, "約瑟", 3, ("mat.1.16",), parents=[(ESAU, "以掃", "P", ["mat.1.16"])]),
        _person(JACOB, "雅各", 50)],
        kin_pair_hops=[])

    _read([Named("約瑟", "mat.1.16"), Named("雅各")])

    assert sorted(graph.calls[1][1]["pairs"]) == [[JOSEPH2, JACOB], [JOSEPH3, JACOB]]


@pytest.mark.parametrize("named", [Named("約瑟"), Named("約瑟", "mat.1.16"), Named("約瑟", "luk.3.23")])
def test_a_name_the_question_writes_after_another_name_is_none_of_the_people_the_graph_knows(monkeypatch, named):
    """亞利馬太的約瑟: the rule's card says no one, and the reading step does not get around it, whether its
    verse holds a 約瑟 or not."""
    graph = _graph(monkeypatch, kin_persons=[
        _person(JOSEPH1, "約瑟", 100, ("gen.30.24",)), _person(JOSEPH2, "約瑟", 5, ("mat.1.16",)),
        _person(JACOB, "雅各", 50)])

    card = _read([named, Named("雅各")], question="亞利馬太的約瑟和雅各是什麼親屬關係")

    assert card.skip_reason == kin_card.NO_PERSON and graph.names() == ["kin_persons"]


def test_a_description_before_a_name_the_question_writes_is_left_to_a_verse_that_holds_one(monkeypatch):
    """在那裏作祭司的約拿單: the 的 says nothing of who he is not, and the verse says who he is."""
    graph = _graph(monkeypatch, kin_persons=[
        _person(JOSEPH1, "約瑟", 100, ("gen.30.24",)), _person(JOSEPH2, "約瑟", 5, ("mat.1.16",)),
        _person(JACOB, "雅各", 50)],
        kin_path=[_path(_edge(JACOB, "PARENT_OF", JOSEPH2, "P", "mat.1.16"), start=JOSEPH2)])
    question = "在那裏作木匠的約瑟和雅各是什麼親屬關係"

    held = _read([Named("約瑟", "mat.1.16"), Named("雅各")], question=question)
    unheld = _read([Named("約瑟", "luk.3.23"), Named("雅各")], question=question)

    assert graph.calls[1][0] == "kin_path" and graph.calls[1][1]["x"] == JOSEPH2 and held.text
    assert unheld.skip_reason == kin_card.NO_PERSON


def test_the_only_pair_of_different_people_needs_no_choosing(monkeypatch):
    graph = _graph(monkeypatch, kin_persons=[
        _person(ABE, "亞伯拉罕", surface="亞伯拉罕"), _person(ABE, "亞伯拉罕", surface="以撒"), _person(ISAAC, "以撒")],
        kin_path=[_path(UP["abe"], start=ABE)])

    _read([Named("亞伯拉罕"), Named("以撒")])

    assert graph.names() == ["kin_persons", "kin_path"]
    assert (graph.calls[1][1]["x"], graph.calls[1][1]["y"]) == (ABE, ISAAC)


@pytest.mark.parametrize("answers, reason", [
    ({"kin_path": []}, kin_card.NO_EDGE),
    ({"kin_path": neo4j_db.Skipped(neo4j_db.TIMEOUT)}, neo4j_db.TIMEOUT)])
def test_no_path_between_the_two_is_no_card(monkeypatch, answers, reason):
    _two(monkeypatch, **answers)

    card = _read(PAIR)

    assert not card.text and card.skip_reason == reason and card.read_by == kin_card.MODEL


def test_a_name_with_no_person_is_no_card(monkeypatch):
    graph = _graph(monkeypatch, kin_persons=[_person(JACOB, "雅各")])

    card = _read([Named("雅各"), Named("瑪土撒拉")])

    assert card.skip_reason == kin_card.NO_PERSON and graph.names() == ["kin_persons"]


def test_the_same_person_twice_is_no_pair(monkeypatch):
    _graph(monkeypatch, kin_persons=[_person(JACOB, "雅各"), _person(JACOB, "雅各", surface="以色列")])

    assert _read([Named("雅各"), Named("以色列")]).skip_reason == kin_card.NO_EDGE


# --- one person and the kinship word --------------------------------------------------------------

def test_one_person_walks_the_way_the_word_asks(monkeypatch):
    graph = _graph(monkeypatch, kin_persons=[_person(JACOB, "雅各", units=("gen.25.26",))],
                   kin_up=[TWO_UP, _path(UP["isaac"])])

    card = _read([Named("雅各", "gen.25.26")], Cue(up=2))

    assert graph.names() == ["kin_persons", "kin_up"]
    assert (graph.calls[1][1]["x"], graph.calls[1][1]["depth"]) == (JACOB, 2)
    assert "亞伯拉罕 是 以撒 的父母之一" in card.text and card.hops == 2 and "結論：" not in card.text


def test_a_maternal_word_keeps_only_the_mothers_side(monkeypatch):
    by_father = _path(UP["isaac"], UP["abe"], start=JACOB)
    mother = _edge(SARAH, "PARENT_OF", JACOB, "M", "gen.25.21")
    by_mother = _path(mother, _edge(ESAU, "PARENT_OF", SARAH, "P", "gen.24.15"), start=JACOB)
    _graph(monkeypatch, kin_persons=[_person(JACOB, "雅各")], kin_up=[by_father, by_mother, _path(mother, start=JACOB)])

    card = _read([Named("雅各")], Cue(up=2), maternal=True)

    assert card.nodes == (SARAH, JACOB, ESAU) and "亞伯拉罕" not in card.text


def test_a_maternal_word_with_no_mothers_edge_is_no_card(monkeypatch):
    _graph(monkeypatch, kin_persons=[_person(JACOB, "雅各")], kin_up=[TWO_UP])

    assert _read([Named("雅各")], Cue(up=2), maternal=True).skip_reason == kin_card.NO_EDGE


def test_a_grandchild_through_a_daughter(monkeypatch):
    son = _path(_edge(ABE, "PARENT_OF", ISAAC, "P", "gen.21.3"), _edge(ISAAC, "PARENT_OF", JACOB, "P", "gen.25.26"))
    daughter = _path(_edge(ABE, "PARENT_OF", SARAH, "P", "gen.20.12"), _edge(SARAH, "PARENT_OF", ESAU, "M", "gen.25.25"))
    _graph(monkeypatch, kin_persons=[_person(ABE, "亞伯拉罕")], kin_down=[son, daughter])

    card = _read([Named("亞伯拉罕")], Cue(down=2), maternal=True)

    assert card.nodes == (ABE, SARAH, ESAU)


def test_a_shared_name_the_rules_cannot_settle_is_no_card(monkeypatch):
    graph = _graph(monkeypatch, kin_persons=[
        _person(JOSEPH1, "約瑟", 100, ("gen.30.24",), parents=[(JACOB, "雅各", "P", ["gen.30.24"])]),
        _person(JOSEPH2, "約瑟", 5, ("mat.1.16",), parents=[(ISAAC, "以撒", "P", ["mat.1.16"])])])

    card = _read([Named("約瑟")], Cue(up=1))

    assert card.skip_reason == kin_card.NO_PERSON and graph.names() == ["kin_persons"]


def test_the_pool_does_not_settle_a_shared_name_and_the_verse_does(monkeypatch):
    people = [
        _person(JOSEPH1, "約瑟", 100, ("gen.30.24",), parents=[(JACOB, "雅各", "P", ["gen.30.24"])]),
        _person(JOSEPH2, "約瑟", 5, ("mat.1.16", "mat.1.18", "mat.1.19"), parents=[(ISAAC, "以撒", "P", ["mat.1.16"])])]
    up = [_path(_edge(ISAAC, "PARENT_OF", JOSEPH2, "P", "mat.1.16"), start=JOSEPH2)]
    pool = _pool_with("mat.1.16", "mat.1.18", "mat.1.19")

    _graph(monkeypatch, kin_persons=people, kin_up=up)
    by_pool = _read([Named("約瑟")], Cue(up=1), pool=pool)
    graph = _graph(monkeypatch, kin_persons=people, kin_up=up)
    by_verse = _read([Named("約瑟", "mat.1.18")], Cue(up=1), pool=pool)

    assert by_pool.skip_reason == kin_card.NO_PERSON
    assert by_verse.text and graph.calls[1][1]["x"] == JOSEPH2


def test_rows_of_one_person_need_no_verse(monkeypatch):
    """Two Persons of the name with the same parent are one person listed twice."""
    graph = _graph(monkeypatch, kin_persons=[
        _person(JOSEPH1, "約瑟", 100, parents=[(JACOB, "雅各", "P", ["gen.30.24"])]),
        _person(JOSEPH2, "約瑟", 5, parents=[(JACOB, "雅各", "P", ["gen.35.24"])])],
        kin_up=[_path(_edge(JACOB, "PARENT_OF", JOSEPH1, "P", "gen.30.24"), start=JOSEPH1)])

    card = _read([Named("約瑟")], Cue(up=1))

    assert card.text and graph.calls[1][1]["x"] == JOSEPH1


@pytest.mark.parametrize("people", [
    [_person(JACOB, "雅各")],
    [_person(JOSEPH1, "雅各", 100, ("gen.30.24",)), _person(JOSEPH2, "雅各", 5, ("mat.1.16",))]])
def test_one_person_whose_verse_no_one_mentions_is_no_card(monkeypatch, people):
    """腓力 at Acts 8:5: the one 腓力 the graph knows is another man, and no path is there to tell."""
    graph = _graph(monkeypatch, kin_persons=people, kin_up=[TWO_UP])

    card = _read([Named("雅各", "act.8.5")], Cue(up=1))

    assert card.skip_reason == kin_card.UNHELD and graph.names() == ["kin_persons"]


def test_who_has_the_edge_asked_for_does_not_settle_a_shared_name(monkeypatch):
    """Two 約瑟 the verse holds, with other parents: that only one has a wife on record does not say he is meant."""
    graph = _graph(monkeypatch, kin_persons=[
        _person(JOSEPH1, "約瑟", 100, ("mat.1.16",), parents=[(JACOB, "雅各", "P", ["gen.30.24"])]),
        _person(JOSEPH2, "約瑟", 5, ("mat.1.16",), parents=[(ISAAC, "以撒", "P", ["mat.1.16"])], spouses=1)])

    card = _read([Named("約瑟", "mat.1.16")], Cue(side=("SPOUSE_OF",)))

    assert card.skip_reason == kin_card.NO_PERSON and graph.names() == ["kin_persons"]


@pytest.mark.parametrize("question, noted", [
    ("那個抓住腳跟出生的人，他的哥哥是誰", True), ("那個抓住腳跟出生的人，他的兄弟姊妹有誰", False)])
def test_a_question_asking_for_a_brother_is_told_the_graph_does_not_tell_brothers_from_sisters(
        monkeypatch, question, noted):
    _graph(monkeypatch, kin_persons=[_person(JACOB, "雅各", units=("gen.25.26",), siblings=1)],
           kin_side=[_path(_edge(JACOB, "SIBLING_OF", ESAU, "", "gen.25.26"), start=JACOB)])

    card = _read([Named("雅各", "gen.25.26")], Cue(side=("SIBLING_OF",)), question=question)

    assert "雅各 與 以掃 是兄弟姊妹" in card.text and (kin_card.SIBLING_NOTE in card.text) is noted


def test_one_person_and_no_word_is_no_card(monkeypatch):
    _graph(monkeypatch, kin_persons=[_person(JACOB, "雅各")])

    assert _read([Named("雅各")]).skip_reason == kin_card.NO_CUE


def test_neo4j_not_answering_is_a_skip_reason(monkeypatch):
    _graph(monkeypatch, kin_persons=neo4j_db.Skipped(neo4j_db.UNAVAILABLE))

    card = _read(PAIR)

    assert card.skip_reason == neo4j_db.UNAVAILABLE and card.read_by == kin_card.MODEL


# --- what is said as a conclusion -------------------------------------------------------------------

BY_MOTHER = _path(_edge(SARAH, "PARENT_OF", JACOB, "M", "gen.25.21"), _edge(ABE, "PARENT_OF", SARAH, "P", "gen.20.12"),
                  start=JACOB)
REBEKAH, LABAN, LEAH, DINAH = "e000301", "e000302", "e000303", "e000304"
UNCLE = _labelled([(JACOB, "雅各"), (REBEKAH, "利百加"), (LABAN, "拉班")],
                  _edge(REBEKAH, "PARENT_OF", JACOB, "M", "gen.25.26"), _edge(REBEKAH, "SIBLING_OF", LABAN, "", "gen.24.29"))
FATHER_IN_LAW = _labelled([(JACOB, "雅各"), (LEAH, "利亞"), (LABAN, "拉班")],
                          _edge(JACOB, "SPOUSE_OF", LEAH, "", "gen.29.23"), _edge(LABAN, "PARENT_OF", LEAH, "P", "gen.29.16"))
THIRD = _labelled([(JACOB, "雅各"), (DINAH, "底拿"), (LABAN, "拉班")],
                  _edge(JACOB, "SIBLING_OF", DINAH, "", "gen.30.21"), _edge(DINAH, "SPOUSE_OF", LABAN, "", "gen.30.21"))
BY_A_PARENT = _labelled([(JACOB, "雅各"), (ISAAC, "以撒"), (ABE, "亞伯拉罕")],
                        UP["isaac"], _edge(ISAAC, "PARENT_OF", ABE, "P", "2ki.15.1"))
BY_A_CHILD = _labelled([(JACOB, "雅各"), (ESAU, "以掃"), (ABE, "亞伯拉罕")],
                       _edge(JACOB, "PARENT_OF", ESAU, "P", "2ki.15.7"), _edge(ABE, "PARENT_OF", ESAU, "P", "2ch.26.23"))
ASKS_OF_TWO = "雅各和亞伯拉罕是什麼關係"


def _jacob_and_laban(monkeypatch, *paths):
    return _graph(monkeypatch, kin_persons=[_person(JACOB, "雅各"), _person(LABAN, "拉班")], kin_path=list(paths))


def _two_josephs(monkeypatch, *hops):
    """Two 約瑟 the graph does not show to be one man, and the paths each has to 雅各."""
    return _graph(monkeypatch, kin_persons=[
        _person(JOSEPH1, "約瑟", 100, ("gen.30.24",), parents=[(ABE, "亞伯拉罕", "P", ["gen.30.24"])]),
        _person(JOSEPH2, "約瑟", 5, ("mat.1.16",), parents=[(ISAAC, "以撒", "P", ["mat.1.16"])]),
        _person(JACOB, "雅各", 50)],
        kin_pair_hops=[{"x": joseph, "y": JACOB, "hops": n} for joseph, n in hops],
        kin_path=[_path(_edge(JACOB, "PARENT_OF", JOSEPH2, "P", "mat.1.16"), start=JOSEPH2)])


def test_the_path_that_knows_the_mother_speaks_whichever_comes_first(monkeypatch):
    _two(monkeypatch, kin_path=[BY_MOTHER, TWO_UP])

    text = _read(PAIR).text

    assert text.count("結論：") == 1 and "亞伯拉罕 是 雅各 的外祖父或外祖母" in text


def test_two_paths_that_take_different_steps_each_conclude(monkeypatch):
    _jacob_and_laban(monkeypatch, UNCLE, FATHER_IN_LAW)

    text = _read([Named("雅各", "gen.1.1"), Named("拉班", "gen.1.1")]).text

    assert text.count("結論：") == 2
    assert "拉班 是 雅各 的父母的兄弟姊妹" in text and "拉班 是 雅各 的配偶的父母" in text


def test_no_more_conclusions_than_the_card_has_room_for(monkeypatch):
    _jacob_and_laban(monkeypatch, UNCLE, FATHER_IN_LAW, THIRD)

    text = _read([Named("雅各", "gen.1.1"), Named("拉班", "gen.1.1")]).text

    assert text.count("路徑：") == 3 and text.count("結論：") == kin_card.MAX_CONCLUSIONS == 2


def test_two_who_share_a_parent_and_a_child_may_be_one_person_and_get_no_conclusion(monkeypatch):
    """亞撒利雅 and 烏西雅: one king under two names, each a son of 亞瑪謝 and the father of 約坦. The card
    called them brothers."""
    _two(monkeypatch, kin_path=[BY_A_PARENT, BY_A_CHILD])

    text = _read(PAIR).text

    assert text.count("路徑：") == 2 and "結論：" not in text


@pytest.mark.parametrize("path, said", [
    (BY_A_PARENT, "雅各 與 亞伯拉罕 是兄弟姊妹"), (BY_A_CHILD, "雅各 與 亞伯拉罕 有共同的子女")])
def test_two_who_share_only_a_parent_or_only_a_child_are_concluded(monkeypatch, path, said):
    _two(monkeypatch, kin_path=[path])

    assert said in _read(PAIR).text


def test_a_pair_chosen_over_another_connected_pair_is_shown_without_a_conclusion(monkeypatch):
    """約拿單 and 大衛: a nephew of that name two hops away, the son of 掃羅 three."""
    _two_josephs(monkeypatch, (JOSEPH2, 1), (JOSEPH1, 3))

    card = _read([Named("約瑟"), Named("雅各")])

    assert "路徑：" in card.text and "結論：" not in card.text


def test_a_pair_one_of_whom_was_read_with_no_verse_is_not_concluded(monkeypatch):
    """那位牧童和先知拿單: no passage says which 拿單, and the only pair with a path is the son of 大衛."""
    _two_josephs(monkeypatch, (JOSEPH2, 1))

    text = _read([Named("約瑟"), Named("雅各", "gen.1.1")]).text

    assert "路徑：約瑟 是 雅各 的子女" in text and "結論：" not in text


@pytest.mark.parametrize("hops, concluded", [([(JOSEPH2, 1)], True), ([(JOSEPH2, 1), (JOSEPH1, 3)], False)])
def test_the_rules_card_does_not_conclude_for_a_contested_pair(monkeypatch, hops, concluded):
    _two_josephs(monkeypatch, *hops)

    card = _concluded("約瑟和雅各是什麼關係")

    assert "路徑：" in card.text and ("結論：" in card.text) is concluded


@pytest.mark.parametrize("question, concluded", [
    (ASKS_OF_TWO, True), ("雅各與亞伯拉罕兩人之間有什麼親屬關係？", True), ("請問雅各、亞伯拉罕的關係是什麼", True),
    ("雅各和亞伯拉罕在家譜上到底是什麼關係", True),
    ("雅各和亞伯拉罕的關係破裂之後，那位王子和那位公主是什麼關係", False),      # asks about two others
    ("雅各和亞伯拉罕的關係破裂之後那位王子和那位公主是什麼關係", False),
    ("雅各和亞伯拉罕的那位朋友是什麼關係", False),
    ("雅各和亞伯拉罕是什麼關係？雅各的父親是誰", False),                        # a word to walk by
    ("亞伯拉罕、以撒和雅各是什麼關係", False),                                  # a third name, not in the graph
    ("雅各、亞伯拉罕和雅各是什麼關係", False),                                  # two people of one name, and a third
    ("以撒死後，雅各和亞伯拉罕是什麼關係", False),                              # a third name in another clause
    ("先知雅各和亞伯拉罕是什麼關係", False), ("猶大王雅各和亞伯拉罕是什麼關係", False),      # which 雅各 is said
    ("聖經中雅各和亞伯拉罕是什麼關係", True), ("那麼雅各及亞伯拉罕是什麼關係", True),
    ("雅各跟亞伯拉罕是什麼關係", True), ("雅各同亞伯拉罕是什麼關係", True)])
def test_the_rules_card_concludes_only_for_a_question_about_the_two_and_nothing_else(monkeypatch, question,
                                                                                     concluded):
    _two(monkeypatch, kin_path=[TWO_UP])

    card = _concluded(question)

    assert "路徑：" in card.text and ("結論：" in card.text) is concluded


def test_the_conclusion_lines_take_no_room_from_the_rows(monkeypatch):
    """The card with them shows what the card without them shows."""
    monkeypatch.setattr(kin_card.settings, "kin_card_max_rows", 3)
    _two(monkeypatch, kin_path=[TWO_UP])

    plain, concluded = _build(ASKS_OF_TWO), _concluded(ASKS_OF_TWO)

    lines = concluded.text.split("\n")
    assert lines[2].startswith(GRANDSON) and lines[:2] + lines[3:] == plain.text.split("\n")
    assert "未列" not in concluded.text and (concluded.edges, concluded.evidence) == (plain.edges, plain.evidence)


def test_the_conclusion_stands_under_its_path_when_the_rows_are_cut(monkeypatch):
    monkeypatch.setattr(kin_card.settings, "kin_card_max_rows", 2)
    _two(monkeypatch, kin_path=[TWO_UP])

    lines = _concluded(ASKS_OF_TWO).text.split("\n")

    assert lines[1].startswith("路徑：") and lines[2].startswith(GRANDSON) and lines[3:] == ["另有 2 條關係未列"]


# --- one person and the word, further ---------------------------------------------------------------

def test_of_one_persons_records_the_one_with_the_edge_asked_for_walks(monkeypatch):
    graph = _graph(monkeypatch, kin_persons=[
        _person(JOSEPH1, "約瑟", 100), _person(JOSEPH2, "約瑟", 5, parents=[(JACOB, "雅各", "P", ["gen.35.24"])])],
        kin_up=[_path(_edge(JACOB, "PARENT_OF", JOSEPH2, "P", "gen.35.24"), start=JOSEPH2)])

    card = _read([Named("約瑟")], Cue(up=1))

    assert card.text and graph.calls[1][1]["x"] == JOSEPH2


def test_a_mother_in_law_is_reached_through_a_spouse_on_the_read_card_too(monkeypatch):
    _graph(monkeypatch, kin_persons=[_person(JACOB, "雅各", units=("gen.25.26",))],
           kin_near=[FATHER_IN_LAW, _path(_edge(JACOB, "SIBLING_OF", ESAU, "", "gen.25.26"), start=JACOB)])

    card = _read([Named("雅各", "gen.25.26")], Cue(near=True, in_law=SPOUSE_FIRST))

    assert "拉班 是 利亞 的父母之一" in card.text and "以掃" not in card.text


def test_a_brother_asked_about_with_no_sibling_row_gets_no_note(monkeypatch):
    _graph(monkeypatch, kin_persons=[_person(JACOB, "雅各", units=("gen.25.26",), spouses=1)],
           kin_side=[_path(_edge(JACOB, "SPOUSE_OF", SARAH, "", "gen.29.23"), start=JACOB)])

    card = _read([Named("雅各", "gen.25.26")], Cue(side=("SPOUSE_OF",)), question="那個騙了哥哥的人，他的妻子是誰")

    assert card.text and kin_card.SIBLING_NOTE not in card.text


def test_a_maternal_word_with_the_mother_and_no_one_above_her_is_no_card(monkeypatch):
    mother = _edge(SARAH, "PARENT_OF", JACOB, "M", "gen.25.21")
    _graph(monkeypatch, kin_persons=[_person(JACOB, "雅各")], kin_up=[_path(mother, start=JACOB)])

    assert _read([Named("雅各")], Cue(up=2), maternal=True).skip_reason == kin_card.NO_EDGE


def test_a_read_name_is_looked_up_by_the_lexicons_spellings_too():
    """耶路巴力 is 耶路‧巴力 in the graph: 26 names of the build find their person only by the dotted spelling."""
    lexicon = routing.parse_lexicon(document(
        names=[name("耶路巴力", "nm:5c0000000001", "Person", label="耶路‧巴力", kind="dotless")], books=[*BOOK_TERMS]))

    assert kin_people.end_of_name("耶路巴力", lexicon).lookups == ("耶路巴力", "耶路‧巴力")
    assert kin_people.end_of_name("瑪土撒拉", lexicon).lookups == ("瑪土撒拉",)
