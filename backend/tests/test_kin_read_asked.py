"""Which way a relative word is walked: whose relative the person is, who the person's relative is, or neither."""

import pytest

from test_kin_read import _relative
from utils.kg import kin_read

ARK = "那位造方舟的人"


def _way(word, question):
    cue = _relative(word, question).cue
    return None if cue is None else (cue.up, cue.down)


# --- whose relative the person is -------------------------------------------------------------------

@pytest.mark.parametrize("asked", ["作了誰的", "成了誰的", "成為誰的", "被稱為誰的", "究竟是誰的", "乃是哪一位的"])
def test_whose_is_read_after_each_word_that_says_the_person_is_one(asked):
    assert _way("兒子", f"{ARK}{asked}兒子？") == (1, 0)


@pytest.mark.parametrize("whom", ["誰", "何人", "什麼人", "什麽人的", "甚麽人的"])
def test_whose_is_read_with_的_left_out_and_in_the_other_spelling(whom):
    assert _way("兒子", f"{ARK}是{whom}兒子？") == (1, 0)


@pytest.mark.parametrize("asked, word", [
    ("，娶了誰的女兒為妻", "女兒"), ("後來膏了誰的兒子作王", "兒子"), ("，曾為誰的兒子哀哭", "兒子"),
    ("，向誰的子孫買了那塊地", "子孫"), ("，他哪一個妻子所生的兒子接續他作王", "兒子"),
    ("，他哪一個兒子的後代住在迦南地", "後代"), ("，他哪個兒子的母親是拿瑪", "母親")])
def test_whose_relative_someone_else_is_walks_neither_way(asked, word):
    """娶了誰的女兒 does not say the person is the daughter: the card of his own parents answers nothing asked."""
    assert _relative(word, f"{ARK}{asked}？").skip_reason == kin_read.NO_WORD


@pytest.mark.parametrize("asked", ["是何人最小的兒子", "是什麼人的第八個兒子", "是甚麼人年老時所生的兒子"])
def test_whose_asked_with_any_asking_word_and_not_read_walks_neither_way(asked):
    assert _relative("兒子", f"{ARK}{asked}？").skip_reason == kin_read.NO_WORD


# --- who the person's relative is -------------------------------------------------------------------

@pytest.mark.parametrize("where", ["哪裏", "哪裡", "哪兒"])
def test_where_in_the_words_own_clause_asks_about_no_one(where):
    assert _way("兒子", f"{ARK}在{where}生的兒子是誰？") == (0, 1)


def test_which_of_them_is_the_relative_is_read_with_a_few_words_between():
    assert _way("兒子", f"哪一位先知是{ARK}的兒子？") == (0, 1)


# --- the word standing more than once ---------------------------------------------------------------

@pytest.mark.parametrize("then", [
    "上帝後來與他和他的兒子立了什麼約？", "他帶着妻子、兒子和兒婦進方舟的時候幾歲？",
    "為什麼他父親說「這個兒子必安慰我們」？", "洪水以後，他的兒子們往哪裏去了？"])
def test_a_word_asked_whose_and_only_mentioned_after_walks_neither_way(then):
    """Which of the two the model meant by the word is not told."""
    assert _relative("兒子", f"{ARK}是誰的兒子？{then}").skip_reason == kin_read.NO_WORD


@pytest.mark.parametrize("then", [
    "他的兒子又是誰？", "他有幾個兒子？", "他的兒子叫什麼名字？", "他的兒子當中，誰受了咒詛？", "至於他的兒子，一共有幾個？"])
def test_a_word_asked_whose_and_then_asked_for_is_left_as_it_is(then):
    assert _way("兒子", f"{ARK}是誰的兒子？{then}") == (0, 1)


def test_a_word_only_mentioned_is_the_relative_the_model_read():
    assert _way("兒子", f"{ARK}和他的兒子後來怎樣了？") == (0, 1)


# --- two questions with no mark between -------------------------------------------------------------

@pytest.mark.parametrize("gap", [" ", "　", "\n", "、", "：", "……"])
@pytest.mark.parametrize("first, second, word", [
    ("是哪一位", "他的父親是誰", "父親"), ("住在哪個地方", "他的兒子是誰", "兒子"), ("是哪一位族長", "他的祖父是誰", "祖父")])
def test_the_asking_of_one_question_is_not_read_into_the_next(gap, first, second, word):
    """是哪一位 他的父親是誰: 哪一位 asks who he is, and not whose father."""
    assert _relative(word, f"{ARK}{first}{gap}{second}").skip_reason == kin_read.NO_WORD


@pytest.mark.parametrize("question", [
    "挪亞 是 誰 的 兒子", "挪亞是誰的 兒子", f"{ARK} 是 哪一位 族長 的 兒子", f"{ARK}是誰和妻子、使女所生的兒子"])
def test_a_blank_or_a_list_inside_the_asking_is_never_read_the_other_way(question):
    assert _way("兒子", question) in (None, (1, 0))


# --- one of several ---------------------------------------------------------------------------------

@pytest.mark.parametrize("word, asked", [
    ("小兒子", "是誰最小的兒子"), ("大兒子", "是誰的第一個兒子"), ("長孫", "是誰的第一個孫子"), ("小女兒", "是誰最小的女兒")])
def test_one_of_several_not_written_as_such_is_asked_where_its_word_stands(word, asked):
    assert _relative(word, f"{ARK}{asked}？").skip_reason == kin_read.NO_WORD


@pytest.mark.parametrize("question, way", [
    (f"{ARK}是誰的小兒子？", (1, 0)), (f"{ARK}，他的小兒子是誰？", (0, 1)), (f"{ARK}，他最小的兒子是誰？", (0, 1))])
def test_one_of_several_is_read_the_way_it_is_asked(question, way):
    assert _way("小兒子", question) == way


@pytest.mark.parametrize("word", ["長子", "次子", "眾子"])
def test_a_table_word_that_begins_with_such_a_character_is_read_whole(word):
    cue = _relative(word).cue

    assert cue is not None and (cue.up, cue.down, cue.side) == (0, 1, ())


@pytest.mark.parametrize("word", ["大丈夫", "小妾", "大父親", "長外祖"])
def test_a_spouse_or_a_forebear_after_such_a_character_is_not_read(word):
    assert _relative(word).skip_reason == kin_read.NO_WORD


def test_the_second_of_several_brothers_is_still_a_brother():
    assert _relative("次兄").cue.side == ("SIBLING_OF",)


# --- 是誰 right before the word, the 的 left out -------------------------------------------------------

@pytest.mark.parametrize("question, word", [
    (f"{ARK}是誰父親是誰", "父親"), (f"{ARK}的妻子是誰兒子叫什麼名字", "兒子"),
    (f"{ARK}的父親是誰母親又是誰？", "母親"), (f"{ARK}是誰兒子有幾個", "兒子")])
def test_who_asked_of_someone_and_the_word_asked_for_next_with_no_mark_between_walks_neither_way(question, word):
    """是誰父親是誰 asks who he is and then for the father: not read as whose father he is, nor as his father."""
    assert _relative(word, question).skip_reason == kin_read.NO_WORD


@pytest.mark.parametrize("then", [
    "又是誰的孫子？", "是誰孫子", "是哪個支派的人？", "有幾個哥哥？", "叫什麼名字？", "又是誰父親？", "是哪一位"])
def test_whose_with_the_的_left_out_and_an_asking_that_goes_on_is_never_the_persons_own_relative(then):
    """是誰兒子又是誰的孫子 asks whose son he is: the card of his sons answers the opposite question."""
    assert _relative("兒子", f"{ARK}是誰兒子{then}").skip_reason == kin_read.NO_WORD


@pytest.mark.parametrize("then", ["他住在哪裏", "的妻子叫什麼", "母親是誰"])
def test_the_的_left_out_before_a_word_that_neither_closes_nor_is_asked_for_walks_neither_way(then):
    assert _relative("兒子", f"{ARK}是誰兒子{then}").skip_reason == kin_read.NO_WORD


@pytest.mark.parametrize("end", ["", "？", "呢？", "，他後來作了什麼", " 他活了幾歲", "（創世記）", "之一？", "\n"])
@pytest.mark.parametrize("whom", ["誰的", "誰"])
def test_whose_is_read_where_the_word_closes_its_phrase(whom, end):
    assert _way("兒子", f"{ARK}是{whom}兒子{end}") == (1, 0)


@pytest.mark.parametrize("first, second, word, ways", [
    ("是誰", "父親是誰", "父親", [(1, 0)]), ("是誰", "兒子有幾個", "兒子", [(0, 1)]),
    ("是哪個支派的人", "兒子是誰", "兒子", [None, (0, 1)]), ("是誰的後代", "父親是誰", "父親", [None, (1, 0)])])
def test_one_line_break_ends_the_asking_before_it(first, second, word, ways):
    """``$`` also matches before a line break that ends the text read so far."""
    assert _way(word, f"{ARK}{first}\n{second}") in ways


# --- whose, and the person not said to be that relative -----------------------------------------------

@pytest.mark.parametrize("asked, word", [
    ("死後，是誰的兒子接續他作王", "兒子"), ("是誰的兒子的妻子", "兒子"), ("，在米甸娶的是誰的女兒", "女兒"),
    ("最疼愛的是哪一個妻子所生的兒子", "兒子"), ("膏立的是誰的兒子", "兒子"),
    ("在米甸娶的是誰女兒", "女兒"), ("膏立的是何人兒子", "兒子"), ("所娶的是什麼人女兒呢", "女兒")])
def test_whose_that_does_not_say_the_person_is_that_relative_walks_neither_way(asked, word):
    """是誰的兒子接續他作王 goes on after the word; 娶的是誰的女兒 says who the one he married is, the 的 left out or not."""
    assert _relative(word, f"{ARK}{asked}？").skip_reason == kin_read.NO_WORD


@pytest.mark.parametrize("then", [
    "他的兒子們後來往哪個地方去了？", "他把兒子的名分賣給了誰？", "他帶着兒子進方舟的時候，是誰把門關上的？",
    "他的兒子後來被誰殺了？"])
def test_an_asking_that_belongs_to_another_verb_does_not_ask_for_the_word(then):
    assert _relative("兒子", f"{ARK}是誰的兒子？{then}").skip_reason == kin_read.NO_WORD


@pytest.mark.parametrize("then", [
    "他的兒子們分別是誰？", "他的兒子叫什麼？", "他的兒子們的名字是什麼？", "他的兒子中最小的是哪一位？", "他的兒子都有誰？"])
def test_an_asking_of_the_words_own_asks_for_it(then):
    assert _way("兒子", f"{ARK}是誰的兒子？{then}") == (0, 1)
