"""What a path between two people makes them to each other (utils.kg.kin_terms)."""

import pytest

from utils.kg import kin_terms
from utils.kg.kin_terms import Step

UP, DOWN, SIBLING, SPOUSE = kin_terms.UP, kin_terms.DOWN, kin_terms.SIBLING, kin_terms.SPOUSE
MOTHER = Step(UP, mother=True)


def _steps(text: str) -> list[Step]:
    return [Step({"U": UP, "D": DOWN, "S": SIBLING, "W": SPOUSE}[c]) for c in text]


def _of(text: str) -> str:
    """What the last person of the path is to the first."""
    return kin_terms.relation(_steps(text)).forward


def _back(text: str) -> str:
    return kin_terms.relation(_steps(text)).backward


# --- direct lines ---------------------------------------------------------------------------------

@pytest.mark.parametrize("path, said", [
    ("U", "父母之一"), ("UU", "祖父母或外祖父母"), ("UUU", "曾祖父母輩"), ("UUUU", "高祖父母輩"),
])
def test_an_ancestor_is_named_by_how_many_generations_up(path, said):
    assert said in _of(path)


def test_an_ancestor_beyond_the_named_generations_is_counted():
    assert "往上第 6 代" in _of("UUUUUU")


@pytest.mark.parametrize("path, said", [
    ("D", "子女"), ("DD", "孫輩"), ("DDD", "曾孫輩"), ("DDDD", "玄孫輩"),
])
def test_a_descendant_is_named_by_how_many_generations_down(path, said):
    assert said in _of(path)


def test_the_other_direction_is_said_too():
    found = kin_terms.relation(_steps("UUUU"))
    assert "高祖父母輩" in found.forward and "玄孫輩" in found.backward


def test_a_parent_edge_all_of_whose_evidence_writes_a_mother_reads_as_mother():
    assert kin_terms.relation([MOTHER]).forward == "母親"


def test_a_parent_edge_without_a_mother_role_is_no_father():
    assert "父親" not in _of("U") and _of("U") == "父母之一"


def test_a_grandparent_through_the_mother_is_maternal():
    assert kin_terms.relation([MOTHER, Step(UP)]).forward == "外祖父或外祖母"


def test_a_grandmother_is_said_when_the_far_edge_writes_a_mother():
    assert kin_terms.relation([Step(UP), MOTHER]).forward == "祖母或外祖母"
    assert kin_terms.relation([MOTHER, MOTHER]).forward == "外祖母"


# --- collateral lines -----------------------------------------------------------------------------

def test_a_sibling_edge_is_brother_or_sister():
    assert _of("S") == "兄弟姊妹" and _back("S") == "兄弟姊妹"


def test_two_children_of_one_parent_are_siblings():
    assert "兄弟姊妹" in _of("UD")


@pytest.mark.parametrize("path", ["US", "UUD"])
def test_a_parents_sibling_is_an_uncle_or_aunt(path):
    assert "父母的兄弟姊妹" in _of(path) and "伯、叔、姑、舅、姨" in _of(path)
    assert "兄弟姊妹的子女" in _back(path)


@pytest.mark.parametrize("path", ["SD", "UDD"])
def test_a_siblings_child_is_a_nephew_or_niece(path):
    assert "兄弟姊妹的子女" in _of(path) and "姪" in _of(path) and "甥" in _of(path)


@pytest.mark.parametrize("path", ["USD", "UUDD"])
def test_children_of_siblings_are_cousins(path):
    assert "堂、表兄弟姊妹" in _of(path) and "堂、表兄弟姊妹" in _back(path)


@pytest.mark.parametrize("path", ["UUS", "UUUD"])
def test_a_grandparents_sibling(path):
    assert "祖父母輩的兄弟姊妹" in _of(path)
    assert "兄弟姊妹的孫輩" in _back(path)


@pytest.mark.parametrize("path", ["UUUDD", "UUDDD", "UUSD", "SDDD"])
def test_a_far_collateral_has_no_term_of_its_own_either_way(path):
    assert _of(path) == _back(path) == "同一位祖先的後代"


# --- by marriage ----------------------------------------------------------------------------------

@pytest.mark.parametrize("path, said, back", [
    ("W", "配偶", "配偶"),
    ("WU", "配偶的父母", "子女的配偶"),
    ("DW", "子女的配偶", "配偶的父母"),
    ("WS", "配偶的兄弟姊妹", "兄弟姊妹的配偶"),
    ("SW", "兄弟姊妹的配偶", "配偶的兄弟姊妹"),
])
def test_kin_by_marriage(path, said, back):
    assert said in _of(path) and back in _back(path)


@pytest.mark.parametrize("path", ["UW", "UWD", "SS", "WW", "WD", "USS", "DUD"])
def test_a_path_no_term_covers_is_no_relation(path):
    """父母之一的配偶, a sibling's sibling, a spouse's spouse: read step by step they say no more than the
    path, and read as kin the two may not be (配偶的配偶 of one man's two wives)."""
    assert kin_terms.relation(_steps(path)) is None and kin_terms.conclusion("甲", "乙", _steps(path)) is None


def test_two_with_a_child_in_common_are_said_to_have_one():
    line = kin_terms.conclusion("以利加拿", "哈拿", _steps("DU"))

    assert "以利加拿 與 哈拿 有共同的子女" in line and "父母之一" not in line


def test_no_steps_is_no_relation():
    assert kin_terms.relation([]) is None


# --- from a path of the graph ---------------------------------------------------------------------

def test_steps_are_read_along_the_path_from_its_first_person():
    edges = [("p1", "PARENT_OF", "a", "P"), ("p1", "SIBLING_OF", "s", ""), ("s", "PARENT_OF", "b", "M")]
    steps = kin_terms.steps_of("a", edges)
    assert [s.kind for s in steps] == [UP, SIBLING, DOWN]
    assert not steps[0].mother and steps[2].mother


def test_a_spouse_edge_reads_the_same_from_either_end():
    assert [s.kind for s in kin_terms.steps_of("b", [("a", "SPOUSE_OF", "b", "")])] == [SPOUSE]


def test_an_edge_that_does_not_touch_the_walker_is_no_path():
    with pytest.raises(ValueError):
        kin_terms.steps_of("a", [("x", "PARENT_OF", "y", "P")])


# --- the conclusion line --------------------------------------------------------------------------

def test_the_conclusion_names_both_people_and_both_directions():
    line = kin_terms.conclusion("可拉", "摩西", _steps("UUDD"))
    assert line.startswith("結論：") and "可拉" in line and "摩西" in line and "堂、表兄弟姊妹" in line


def test_the_conclusion_of_a_direct_line_says_who_is_whose():
    line = kin_terms.conclusion("比撒列", "希斯崙", _steps("UUUU"))
    assert "希斯崙 是 比撒列 的高祖父母輩" in line and "比撒列 是 希斯崙 的玄孫輩" in line


@pytest.mark.parametrize("path, first, last", [
    ("UUUDD", 3, 2), ("UUDDD", 2, 3), ("UUSD", 3, 2), ("SDDD", 1, 4)])
def test_the_conclusion_of_a_far_collateral_counts_each_persons_own_generations(path, first, last):
    line = kin_terms.conclusion("甲", "乙", _steps(path))

    assert f"甲 與 乙 是同一位祖先的後代：甲 是那位祖先往下第 {first} 代，乙 是往下第 {last} 代" in line
    assert "前者" not in line and "後者" not in line


def test_the_steps_known_to_be_through_a_mother_are_counted():
    assert kin_terms.mothers([MOTHER, Step(DOWN)]) == 1 and kin_terms.mothers(_steps("UD")) == 0


def test_the_conclusion_leaves_sex_and_side_to_the_passages():
    line = kin_terms.conclusion("可拉", "摩西", _steps("UUDD"))
    assert "依經文" in line


def test_a_spouses_sibling_through_their_parent_has_the_same_term():
    assert "配偶的兄弟姊妹" in _of("WUD") and "兄弟姊妹的配偶" in _back("WUD")


@pytest.mark.parametrize("path, lineal", [
    ("WD", True), ("UW", True), ("DWD", True), ("WDD", True), ("UUW", True), ("UWU", True),
    ("WU", False), ("DW", False), ("W", False), ("DDW", False), ("WUU", False), ("WS", False), ("DWU", False),
    ("WDW", False), ("UD", False)])
def test_a_line_of_descent_with_one_marriage_on_the_way_is_lineal_but_for_it(path, lineal):
    """配偶的子女 may be one's own child the graph has no edge for; 配偶的父母 and 子女的配偶 are what they say."""
    assert kin_terms.lineal_but_for_a_marriage([step.kind for step in _steps(path)]) is lineal
