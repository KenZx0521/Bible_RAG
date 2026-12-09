"""When the rules' card concludes: a question about two names and nothing that says which of a name is meant."""

import pytest

from test_kin_card import LEXICON
from test_kin_card_read import TWO_UP, _concluded, _two
from utils.kg import kin_people

ASKED = "雅各和亞伯拉罕是什麼關係"


def _concludes(monkeypatch, question):
    _two(monkeypatch, kin_path=[TWO_UP])
    card = _concluded(question)
    assert "路徑：" in card.text
    return "結論：" in card.text


@pytest.mark.parametrize("lead", [
    "那", "到底", "究竟", "聖經裡", "聖經裏的", "在聖經上", "聖經當中", "請問在聖經裡面的", "請問 ", "請問一下", "我想知道",
    "想請問", "請教", "請告訴我", "所以", "根據聖經", "根據聖經，", "按照聖經的記載", "問："])
def test_a_lead_that_says_nothing_of_who_is_meant_leaves_the_question_about_the_two(monkeypatch, lead):
    assert _concludes(monkeypatch, f"{lead}{ASKED}")


@pytest.mark.parametrize("question", ["你知道雅各和亞伯拉罕是什麼關係嗎？", "請說明雅各和亞伯拉罕的關係", "請解釋雅各和亞伯拉罕的關係"])
def test_a_request_to_say_how_the_two_are_related_is_about_the_two(monkeypatch, question):
    assert _concludes(monkeypatch, question)


@pytest.mark.parametrize("lead", ["祭司", "那位先知", "聖經中的先知", "請問使徒", "老", "使徒", "舊約中", "聖經人物"])
def test_a_word_that_says_which_of_the_name_is_no_lead(monkeypatch, lead):
    assert not _concludes(monkeypatch, f"{lead}{ASKED}")


@pytest.mark.parametrize("question", [
    "創世記雅各和亞伯拉罕是什麼關係", "創世記中雅各和亞伯拉罕是什麼關係", "在創世記裡，雅各和亞伯拉罕是什麼關係？",
    "雅各和亞伯拉罕是什麼關係？（指創世記的雅各）", "雅各是一位先知。雅各和亞伯拉罕是什麼關係？",
    "雅各和亞伯拉罕是什麼關係？我問的是那位先知雅各。"])
def test_a_book_or_a_name_written_again_says_which_is_meant_wherever_it_stands(monkeypatch, question):
    """以斯帖記裡，亞哈隨魯和大流士是什麼關係: the one 亞哈隨魯 of the graph is of another book."""
    assert not _concludes(monkeypatch, question)


@pytest.mark.parametrize("question", [
    "身為先知，雅各和亞伯拉罕是什麼關係？", "被擄歸回以後，雅各和亞伯拉罕是什麼關係？", "新約中，雅各和亞伯拉罕是什麼關係？",
    "王上記載，雅各和亞伯拉罕是什麼關係？", "雅各和亞伯拉罕是什麼關係？我是說那位先知。",
    "雅各和亞伯拉罕是什麼關係（我指先知那位）？", "雅各和亞伯拉罕是什麼關係？我問的是攔阻建殿那段時期的兩位。"])
def test_what_says_which_is_meant_may_stand_in_another_clause_or_after_the_relation(monkeypatch, question):
    """拿單和大衛是什麼關係？我是說那位先知: the 拿單 the path found is the son of 大衛."""
    assert not _concludes(monkeypatch, question)


@pytest.mark.parametrize("question", [
    f"{ASKED}？", f"{ASKED}呢？", f"{ASKED}啊", "雅各和亞伯拉罕有什麼關係嗎？", "雅各和亞伯拉罕的關係是什麼？",
    "雅各和亞伯拉罕的關係為何？", "雅各和亞伯拉罕之間的關係如何", "雅各、亞伯拉罕兩個人的關係是怎樣的？",
    "根據聖經記載，雅各和亞伯拉罕 是什麼關係 ？"])
def test_the_asking_after_the_relation_leaves_the_question_about_the_two(monkeypatch, question):
    assert _concludes(monkeypatch, question)


def test_only_a_kinship_word_after_of_is_blanked_in_the_rules_reading_of_a_question():
    """As r14 reads it: 摩西和哥哥亞倫 is still the place 哥亞 to the rule, and so no card of 亞倫."""
    after_of = kin_people.names_read("摩西的哥哥亞倫是誰的兒子", LEXICON)
    bare = kin_people.names_read("摩西和哥哥亞倫是什麼關係", LEXICON)

    assert [hit.surface for hit in after_of] == ["摩西", "亞倫"] and [hit.surface for hit in bare] == ["摩西", "哥亞"]
