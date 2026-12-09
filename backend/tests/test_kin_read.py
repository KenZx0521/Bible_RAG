"""The kinship line's reading step: when it asks, what it asks, and how far its reply is believed."""

import asyncio
import json

import pytest

from ragcommon import routing
from ragcommon.tests.lexicon_doc import document, name
from router_fakes import BOOK_TERMS
from utils import generator
from utils.kg import kin_read
from utils.kg.kin_people import Named

NAMES = ["亞伯拉罕", "挪亞", "以諾", "摩西", "可拉", "利百加", "密迦", "非尼哈", "約拿單", "拿單", "亞伯", "猶大"]
LEXICON = routing.parse_lexicon(document(
    names=[name(n, f"nm:5b{i:010d}", "Person") for i, n in enumerate(NAMES)], books=[*BOOK_TERMS]))

ARK = {"id": "ps:gen.6.9", "book_name": "創世記", "chapter_num": 6, "title": "挪亞", "verse_range": "9-22",
       "start_key": "gen.6.9",
       "content": "**9** 挪亞的後代記在下面。挪亞是個義人。\n\n**10** 挪亞生了三個兒子。\n\n**22** 挪亞就這樣做了。"}
JUDE = {"id": "ps:jud.1.3", "book_name": "猶大書", "chapter_num": 1, "title": "", "verse_range": "14-15",
        "start_key": "jud.1.14",
        "content": "**14** 亞當的七世孫以諾曾預言這些人說：「看哪，主帶着他的千萬聖者降臨，\n\n**15** 要審判眾人。"}
RESULTS = [ARK, JUDE]
QUESTION = "說那預言的人，和那位造方舟的人，是什麼親屬關係？"


def _person(name_, passage=0, verse=0, quote="", in_question=False):
    return {"name": name_, "in_question": in_question, "passage": passage, "verse": verse, "quote": quote}


def _doc(kind="relation", people=(), word=""):
    return {"kind": kind, "relative_word": word, "people": list(people)}


def _borne(doc, question=QUESTION, results=RESULTS):
    return kin_read.borne_out(doc, question, results, LEXICON)


# --- when it asks ---------------------------------------------------------------------------------

@pytest.mark.parametrize("question", [
    "那位造方舟的人，他的曾祖父是誰？", "這兩個人是什麼關係？", "那位女子的丈夫後來怎樣了？"])
def test_a_kinship_word_anywhere_in_the_question_is_for_the_reading_step(question):
    assert kin_read.wants(question, LEXICON)


@pytest.mark.parametrize("question", ["亞伯拉罕獻上了什麼？", "摩西在曠野多少年？"])
def test_a_kinship_character_inside_a_name_asks_nothing(question):
    assert not kin_read.wants(question, LEXICON)


@pytest.mark.parametrize("question", [
    "「稱妻子為妹子」的事件發生過幾次？", "『從埃及召出我的兒子來』如何被引用？", "「愛裏沒有懼怕」如何解釋愛與懼怕的『關係』？"])
def test_a_kinship_word_the_question_only_quotes_asks_nothing(question):
    assert not kin_read.wants(question, LEXICON)


def test_a_kinship_word_beside_a_quote_still_asks():
    assert kin_read.wants("說「我的兒子」的那個人，他的父親是誰？", LEXICON)


# --- what it asks ---------------------------------------------------------------------------------

def test_the_prompt_holds_the_generators_own_blocks_and_tells_the_model_not_to_answer():
    system, user = kin_read.messages(QUESTION, RESULTS)

    assert "不回答問題" in system["content"] and "同名的人很多" in user["content"]
    for block in generator.build_context_blocks(RESULTS):
        assert block in user["content"]
    assert QUESTION in user["content"] and "[2] 猶大書" in user["content"]


def test_the_schema_puts_the_people_last():
    assert list(kin_read.SCHEMA["properties"])[-1] == "people"


# --- the verses of a result -----------------------------------------------------------------------

def test_verses_are_keyed_from_the_start_key():
    assert [(v.unit, v.first) for v in kin_read.verses_of(ARK)] == [("gen.6.9", 9), ("gen.6.10", 10), ("gen.6.22", 22)]


def test_a_verse_number_that_falls_back_is_the_next_chapter():
    block = {"start_key": "gen.6.21", "content": "**21** 甲。\n\n**22** 乙。\n\n**1** 丙。\n\n**2-3** 丁。"}

    assert [v.unit for v in kin_read.verses_of(block)] == ["gen.6.21", "gen.6.22", "gen.7.1", "gen.7.2-3"]


def test_the_results_own_unit_keys_are_used_when_it_lists_one_per_verse():
    block = {"start_key": "gen.6.9", "content": "**9** 甲。\n\n**10** 乙。",
             "unit_refs": [{"unit_key": "gen.6.9"}, {"unit_key": "gen.6.10a"}]}

    assert [v.unit for v in kin_read.verses_of(block)] == ["gen.6.9", "gen.6.10a"]


def test_a_merged_verse_spans_its_numbers():
    block = {"start_key": "gen.24.29", "content": "**29-30** 利百加有一個哥哥。"}

    assert [(v.first, v.last) for v in kin_read.verses_of(block)] == [(29, 30)]


# --- how far the reply is believed ----------------------------------------------------------------

def test_two_people_each_with_the_verse_that_writes_the_name():
    reading = _borne(_doc(people=[_person("以諾", 2, 14, "七世孫以諾曾預言"), _person("挪亞", 1, 22, "挪亞就這樣做了")]))

    assert reading.kind == kin_read.RELATION and reading.found
    assert reading.people == (Named("以諾", "jud.1.14"), Named("挪亞", "gen.6.22"))


def test_a_name_the_question_writes_needs_no_verse():
    reading = _borne(_doc(people=[_person("以諾", 2, 14, "以諾曾預言"), _person("挪亞", in_question=True)]),
                     question="說那預言的人和挪亞是什麼親屬關係？")

    assert reading.people == (Named("以諾", "jud.1.14"), Named("挪亞"))


def test_a_name_the_question_writes_keeps_the_verse_that_tells_which_one_is_meant():
    reading = _borne(_doc(people=[_person("以諾", 2, 14, "以諾曾預言"), _person("挪亞", 1, 22, "", in_question=True)]),
                     question="說那預言的人和挪亞是什麼親屬關係？")

    assert reading.people == (Named("以諾", "jud.1.14"), Named("挪亞", "gen.6.22"))


@pytest.mark.parametrize("question", ["說那預言的人後來娶了誰？那位丈夫生在哪裏？", "那一對夫婦是誰？"])
def test_two_people_are_read_only_from_a_question_that_asks_how_people_are_related(question):
    reading = _borne(_doc(people=[_person("以諾", 2, 14, ""), _person("挪亞", 1, 9, "")]), question=question)

    assert not reading.found and reading.skip_reason == kin_read.NOT_ASKED


@pytest.mark.parametrize("question", ["他和挪亞是什麼關係？", "他是挪亞的甚麼人？", "他和挪亞在血緣上怎麼稱呼？"])
def test_these_questions_ask_how_people_are_related(question):
    assert _borne(_doc(people=[_person("以諾", 2, 14, ""), _person("挪亞", 1, 9, "")]), question=question).found


# 拿單 is no part of what 約拿單 writes, nor 猶大 of 猶大書, nor 亞伯 of 亞伯拉罕: the names are read as the lexicon reads them
@pytest.mark.parametrize("question, name_", [
    ("約拿單的那位摯友，和那位造方舟的人，是什麼親屬關係？", "拿單"),
    ("猶大書裡說那預言的人，和那位造方舟的人，是什麼親屬關係？", "猶大"),
    ("亞伯拉罕的那個侄兒，和那位造方舟的人，是什麼親屬關係？", "亞伯")])
def test_a_name_inside_a_longer_name_or_a_book_is_not_written_in_the_question(question, name_):
    reading = _borne(_doc(people=[_person(name_, in_question=True), _person("挪亞", 1, 9, "")]), question=question)

    assert not reading.found and reading.dropped == (name_,)


def test_a_name_the_question_writes_beside_a_longer_one_stands():
    reading = _borne(_doc(people=[_person("拿單", in_question=True), _person("挪亞", 1, 9, "")]),
                     question="約拿單的朋友和拿單、和那位造方舟的人，是什麼親屬關係？")

    assert reading.people == (Named("拿單"), Named("挪亞", "gen.6.9"))


def test_a_one_character_name_the_question_writes_stands():
    reading = _borne(_doc("relative", [_person("閃", in_question=True)], "兒子"), question="閃的兒子是誰？")

    assert reading.people == (Named("閃"),)


def test_a_cited_verse_that_writes_only_a_longer_name_does_not_bear_the_shorter_out():
    old = {"id": "ps:gen.24.1", "start_key": "gen.24.1", "content": "**1** 亞伯拉罕年紀老邁，向來在一切事上耶和華都賜福給他。"}

    reading = _borne(_doc(people=[_person("亞伯", 3, 1, "亞伯拉罕年紀老邁"), _person("挪亞", 1, 9, "")]),
                     results=[*RESULTS, old])

    assert not reading.found and reading.dropped == ("亞伯",)


def test_a_cited_verse_that_does_not_write_the_name_is_not_believed():
    reading = _borne(_doc(people=[_person("以諾", 2, 15, ""), _person("挪亞", 1, 9, "挪亞是個義人")]))

    assert not reading.found and reading.skip_reason == kin_read.NOT_BORNE_OUT and reading.dropped == ("以諾",)


def test_a_wrong_passage_number_is_put_right_by_the_quote():
    reading = _borne(_doc(people=[_person("以諾", 30, 14, "亞當的七世孫以諾曾預言"), _person("挪亞", 1, 10, "")]))

    assert reading.people[0] == Named("以諾", "jud.1.14")


TWICE = {"id": "ps:gen.7.1", "start_key": "gen.7.1", "content": "**1** 耶和華對挪亞說：挪亞是個義人。"}


# each is turned down for one reason only: three characters; no name in it; two verses hold it
@pytest.mark.parametrize("quote", ["挪亞生", "記在下面。", "挪亞是個義人"])
def test_a_quote_too_short_or_without_the_name_or_found_twice_bears_no_one_out(quote):
    reading = _borne(_doc(people=[_person("挪亞", 9, 99, quote), _person("以諾", 2, 14, "")]), results=[*RESULTS, TWICE])

    assert not reading.found and reading.dropped == ("挪亞",)


def test_a_quote_long_enough_with_the_name_and_found_once_bears_the_person_out():
    reading = _borne(_doc(people=[_person("挪亞", 9, 99, "挪亞生了三個兒子"), _person("以諾", 2, 14, "")]),
                     results=[*RESULTS, TWICE])

    assert reading.people[0] == Named("挪亞", "gen.6.10")


def test_a_name_not_in_the_passages_is_dropped_whatever_the_model_knows():
    reading = _borne(_doc(people=[_person("瑪土撒拉", 1, 9, "瑪土撒拉"), _person("挪亞", 1, 9, "")]))

    assert not reading.found and reading.dropped == ("瑪土撒拉",)


def test_a_relation_needs_two_different_people():
    twice = _borne(_doc(people=[_person("挪亞", 1, 9, ""), _person("挪亞", 1, 10, "")]))
    one = _borne(_doc(people=[_person("挪亞", 1, 9, "")]))

    assert twice.skip_reason == kin_read.NOT_BORNE_OUT and one.skip_reason == kin_read.NOT_BORNE_OUT


def test_a_relative_is_one_person_and_the_direction_of_its_word():
    reading = _borne(_doc("relative", [_person("挪亞", 1, 9, "")], "曾祖父"))

    assert reading.kind == kin_read.RELATIVE and reading.people == (Named("挪亞", "gen.6.9"),)
    assert reading.cue.up == 3 and not reading.maternal


def test_a_maternal_word_is_said():
    reading = _borne(_doc("relative", [_person("挪亞", 1, 9, "")], "外祖父"))

    assert reading.cue.up == 2 and reading.maternal


def test_a_relative_without_a_kinship_word_is_no_reading():
    assert _borne(_doc("relative", [_person("挪亞", 1, 9, "")], "朋友")).skip_reason == kin_read.NO_WORD


@pytest.mark.parametrize("word", ["母親的父親", "同父異母的哥哥", "妹夫", "弟媳", "堂兄弟", "兒子的妻子"])
def test_a_word_that_is_more_than_one_kinship_word_is_no_reading(word):
    """Its first word alone would walk to someone else: 母親的父親 to the mother, 妹夫 to the sister."""
    assert _borne(_doc("relative", [_person("挪亞", 1, 9, "")], word)).skip_reason == kin_read.NO_WORD


@pytest.mark.parametrize("word, asked", [
    ("哥哥", "side"), ("妻子", "side"), ("祖父母", "up"), ("孫女", "down"), ("岳父", "in_law"), ("媳婦", "in_law")])
def test_a_word_that_is_one_kinship_word_is_read_whole(word, asked):
    cue = _borne(_doc("relative", [_person("挪亞", 1, 9, "")], word)).cue

    assert cue is not None and getattr(cue, asked)


@pytest.mark.parametrize("question, word, up, down", [
    ("那位造方舟的人是誰的兒子？", "兒子", 1, 0), ("那位造方舟的人是哪一位的孫子？", "孫子", 2, 0),
    ("那位造方舟的人是誰的父親？", "父親", 0, 1), ("那位造方舟的人是何人的後代？", "後代", 3, 0),
    ("那位造方舟的人，他的兒子是誰？", "兒子", 0, 1), ("誰是那位造方舟的人的兒子？", "兒子", 0, 1),
    ("那位造方舟的人是誰的兒子？", "父親", 1, 0)])
def test_whose_son_someone_is_asks_for_a_parent(question, word, up, down):
    """The model gives the question's own word; after 誰的 the one asked for is at the other end of it."""
    cue = _borne(_doc("relative", [_person("挪亞", 1, 9, "")], word), question=question).cue

    assert (cue.up, cue.down) == (up, down)


@pytest.mark.parametrize("word, in_law", [("岳父", "child"), ("女婿", "spouse")])
def test_whose_father_in_law_someone_is_asks_for_a_childs_spouse(word, in_law):
    cue = _borne(_doc("relative", [_person("挪亞", 1, 9, "")], word), question=f"那位造方舟的人是誰的{word}？").cue

    assert cue.near and cue.in_law == in_law


def test_whose_brother_or_wife_someone_is_asks_the_same_from_either_end():
    cue = _borne(_doc("relative", [_person("挪亞", 1, 9, "")], "哥哥"), question="那位造方舟的人是誰的哥哥？").cue

    assert cue.side == ("SIBLING_OF",) and not (cue.up or cue.down)


def test_whose_grandson_through_a_daughter_keeps_the_mothers_side():
    reading = _borne(_doc("relative", [_person("挪亞", 1, 9, "")], "外孫"), question="那位造方舟的人是誰的外孫？")

    assert reading.cue.up == 2 and reading.maternal


def test_a_relative_with_a_second_person_listed_is_no_reading_of_the_one_borne_out():
    reading = _borne(_doc("relative", [_person("挪亞", 1, 9, ""), _person("瑪土撒拉", 1, 9, "")], "祖父"))

    assert not reading.found and reading.skip_reason == kin_read.NOT_BORNE_OUT and reading.dropped == ("瑪土撒拉",)


def test_none_is_no_reading():
    reading = _borne(_doc("none"))

    assert not reading.found and reading.skip_reason == kin_read.NOT_KINSHIP


@pytest.mark.parametrize("text", ["", "不是 JSON", "[1, 2]", '{"kind": "maybe", "people": []}', '{"kind": "none"}'])
def test_a_reply_that_is_not_the_schemas_object_is_not_parsed(text):
    assert kin_read.parse(text) is None


# --- asking ---------------------------------------------------------------------------------------

class _Llm:
    def __init__(self, reply):
        self.reply, self.calls = reply, []

    async def chat_json(self, messages, schema, max_tokens, thinking, timeout):
        self.calls.append((messages, schema, max_tokens, thinking, timeout))
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def _read(monkeypatch, reply):
    llm = _Llm(reply)
    monkeypatch.setattr(kin_read, "get_llm_client", lambda: llm)
    return asyncio.run(kin_read.read(QUESTION, RESULTS, LEXICON)), llm


def test_the_model_is_asked_once_with_the_schema_thinking_on_and_its_own_timeout(monkeypatch):
    reply = json.dumps(_doc(people=[_person("以諾", 2, 14, ""), _person("挪亞", 1, 9, "")]))

    reading, llm = _read(monkeypatch, reply)

    assert reading.found and [p.surface for p in reading.people] == ["以諾", "挪亞"]
    [(messages, schema, max_tokens, thinking, timeout)] = llm.calls
    assert messages == kin_read.messages(QUESTION, RESULTS) and schema == kin_read.SCHEMA
    assert thinking is True and max_tokens == kin_read.settings.kin_read_max_tokens
    assert timeout == kin_read.settings.kin_read_timeout_s < 120


@pytest.mark.parametrize("reply, reason", [
    ("沒有 JSON", kin_read.NO_JSON), ("", kin_read.NO_JSON), (RuntimeError("timeout"), kin_read.ERROR),
    (TimeoutError("no reply within 45.0 s"), kin_read.TIMED_OUT),
    (NotImplementedError("no schema"), kin_read.UNSUPPORTED)])
def test_a_call_that_fails_is_a_skip_reason(monkeypatch, reply, reason):
    reading, _ = _read(monkeypatch, reply)

    assert not reading.found and reading.skip_reason == reason


# --- a name as the passages write it ----------------------------------------------------------------

def _with_an_alias():
    """As the build's lexicon is: 流便 an older spelling of 呂便; 亞伯蘭 and 亞伯拉罕 two names of their own; 哥亞
    a place, as long as 亞倫 and one character before it in 哥哥亞倫."""
    return routing.parse_lexicon(document(
        names=[name("呂便", "nm:5e0000000001", "Person"), name("挪亞", "nm:5e0000000002", "Person"),
               name("亞伯拉罕", "nm:5e0000000003", "Person"), name("亞伯蘭", "nm:5e0000000004", "Person"),
               name("亞倫", "nm:5e0000000005", "Person"), name("哥亞", "nm:5e0000000006", "Place"),
               name("約拿單", "nm:5e0000000007", "Person"), name("拿單", "nm:5e0000000008", "Person"),
               name("猶大", "nm:5e0000000009", "Person")],
        aliases=[name("流便", "nm:5e0000000001", "Person", label="呂便", kind="alias")], books=[*BOOK_TERMS]))


def test_a_book_the_verse_names_does_not_bear_out_the_person_of_that_name():
    cited = {"id": "ps:rom.9.25", "start_key": "rom.9.25", "content": "**25** 這話記在猶大書上。"}

    reading = _borne(_doc(people=[_person("猶大", 3, 25, "這話記在猶大書上"), _person("挪亞", 1, 9, "")]),
                     results=[*RESULTS, cited])

    assert not reading.found and reading.dropped == ("猶大",)


def test_a_verse_that_writes_the_name_after_a_longer_one_bears_it_out():
    both = {"id": "ps:2sa.7.1", "start_key": "2sa.7.1", "content": "**1** 約拿單和拿單同去。"}

    reading = _borne(_doc(people=[_person("拿單", 3, 1, ""), _person("挪亞", 1, 9, "")]), results=[*RESULTS, both])

    assert reading.people[0] == Named("拿單", "2sa.7.1")


@pytest.mark.parametrize("text, written", [
    ("猶大和他的弟兄", True), ("猶大人都聚集", False), ("猶大支派的首領", False), ("到了猶大地", False)])
def test_a_people_or_a_land_of_the_name_is_not_the_person(text, written):
    assert kin_read._written("猶大", text, LEXICON) is written


def test_a_verse_that_writes_another_spelling_of_the_name_bears_it_out():
    lexicon = _with_an_alias()

    assert kin_read._written("呂便", "流便就回到坑邊", lexicon)
    assert kin_read._written("流便", "呂便就伸手", lexicon)
    assert not kin_read._written("呂便", "挪亞就這樣做了", lexicon)


def test_a_name_the_question_writes_under_another_spelling_needs_no_verse():
    doc = _doc(people=[_person("呂便", in_question=True), _person("挪亞", 1, 9, "")])

    reading = kin_read.borne_out(doc, "流便和那位造方舟的人是什麼親屬關係？", RESULTS, _with_an_alias())

    assert reading.people == (Named("呂便"), Named("挪亞", "gen.6.9"))


def test_two_names_the_lexicon_holds_apart_do_not_bear_each_other_out():
    """亞伯蘭 is 亞伯拉罕 only to the graph: a verse or a question that writes one does not write the other."""
    lexicon = _with_an_alias()
    doc = _doc(people=[_person("亞伯拉罕", in_question=True), _person("挪亞", 1, 9, "")])

    reading = kin_read.borne_out(doc, "亞伯蘭和那位造方舟的人是什麼親屬關係？", RESULTS, lexicon)

    assert not kin_read._written("亞伯拉罕", "亞伯蘭就照着耶和華的吩咐去了", lexicon)
    assert reading.skip_reason == kin_read.NOT_BORNE_OUT and reading.dropped == ("亞伯拉罕",)


@pytest.mark.parametrize("text", ["你要給你哥哥亞倫做聖衣為榮耀", "使你的哥哥亞倫和他的兒子拿答一同就近你", "像你哥哥亞倫死在何珥山上"])
def test_a_kinship_word_before_the_name_does_not_hide_it(text):
    """Read longest and leftmost first, 哥哥亞倫 is the place 哥亞."""
    assert kin_read._written("亞倫", text, _with_an_alias())


@pytest.mark.parametrize("who, text", [("拿單", "掃羅的兒子約拿單"), ("猶大", "他的弟兄猶大人"), ("哥亞", "你哥哥亞倫")])
def test_masking_the_kinship_word_lets_no_other_name_in(who, text):
    assert not kin_read._written(who, text, _with_an_alias())


def test_a_name_the_lexicon_does_not_read_is_written_where_it_stands_as_a_person():
    assert kin_read._written("閃", "挪亞生了閃、含、雅弗", LEXICON)
    assert not kin_read._written("瑪土撒拉", "瑪土撒拉人都聚集", LEXICON)
    assert kin_read._written("瑪土撒拉", "瑪土撒拉人都聚集，瑪土撒拉也來了", LEXICON)


def test_a_quote_of_exactly_the_least_length_bears_the_person_out():
    assert len("挪亞生了") == kin_read.MIN_QUOTE

    reading = _borne(_doc(people=[_person("挪亞", 9, 99, "挪亞生了"), _person("以諾", 2, 14, "")]))

    assert reading.people[0] == Named("挪亞", "gen.6.10")


def test_a_quote_is_found_whatever_its_spacing():
    reading = _borne(_doc(people=[_person("挪亞", 9, 99, "挪亞 生了三個\n兒子"), _person("以諾", 2, 14, "")]))

    assert reading.people[0] == Named("挪亞", "gen.6.10")


def test_a_merged_verse_is_cited_by_any_of_its_numbers():
    merged = {"id": "ps:gen.24.29", "start_key": "gen.24.29", "content": "**29-30** 利百加有一個哥哥。"}

    reading = _borne(_doc(people=[_person("利百加", 3, 30, ""), _person("挪亞", 1, 9, "")]), results=[*RESULTS, merged])

    assert reading.people[0] == Named("利百加", "gen.24.29-30")


@pytest.mark.parametrize("question", [
    "他是挪亞的什麼人？", "他該怎麼稱呼挪亞？", "他是挪亞的親屬嗎？", "他和挪亞是親戚嗎？", "他和挪亞有血緣嗎？"])
def test_each_way_of_asking_how_people_are_related_is_read_alone(question):
    assert _borne(_doc(people=[_person("以諾", 2, 14, ""), _person("挪亞", 1, 9, "")]), question=question).found


# --- the word of the relative asked for -------------------------------------------------------------

def _relative(word, question=QUESTION):
    return _borne(_doc("relative", [_person("挪亞", 1, 9, "")], word), question=question)


@pytest.mark.parametrize("word", [
    "母舅", "妻舅", "妻兄", "妻弟", "妻妹", "父兄", "兄子", "弟婦", "父親兄弟", "妻子父親", "母親姊妹", "孫媳", "姊夫"])
def test_a_compound_without_的_is_more_than_one_kinship_word(word):
    """母舅 is the mother's brother, 妻兄 the wife's, 兄子 the brother's son: the first word alone walks to the
    parents, to the wife, to the brother."""
    assert _relative(word).skip_reason == kin_read.NO_WORD


@pytest.mark.parametrize("word, asks", [
    ("祖父", "up"), ("外祖母", "up"), ("妻子", "side"), ("妻子們", "side"), ("兄弟", "side"), ("兄長", "side"),
    ("妹子", "side"), ("兄弟姊妹", "side"), ("岳父", "near"), ("媳婦", "near"), ("舅父", "near"), ("伯叔", "near")])
def test_a_word_of_one_relative_is_read_whole(word, asks):
    cue = _relative(word).cue

    assert cue is not None and bool(getattr(cue, asks))


@pytest.mark.parametrize("word", ["兒子弟弟", "孫子兄弟", "岳父兄弟", "媳婦姊妹", "妻兒"])
def test_a_child_an_in_law_or_a_wife_with_someone_after_it_is_more_than_one_word(word):
    assert _relative(word).skip_reason == kin_read.NO_WORD


@pytest.mark.parametrize("word, asks", [
    ("小兒子", "down"), ("大女兒", "down"), ("長孫", "down"), ("長兄", "side"), ("眾弟兄", "side"), ("幼弟", "side")])
def test_one_of_several_children_or_siblings_is_still_that_relative(word, asks):
    """The card lists them all; which is the eldest is left to the passages."""
    cue = _relative(word).cue

    assert cue is not None and bool(getattr(cue, asks)) and not cue.near


@pytest.mark.parametrize("word", ["小叔", "大伯", "小舅子", "眾母舅", "大祭司", "長老", "次女", "小小兒子"])
def test_a_word_before_any_other_relative_is_not_read(word):
    assert _relative(word).skip_reason == kin_read.NO_WORD


def test_a_grandchild_through_a_daughter_is_maternal_from_the_word():
    reading = _relative("外孫", "那位造方舟的人，他的外孫是誰？")

    assert reading.cue.down == 2 and reading.maternal


@pytest.mark.parametrize("word, in_law", [("外甥", ""), ("外甥女", ""), ("姪兒", ""), ("兒婦", "child")])
def test_the_translations_own_words_for_a_nephew_and_a_sons_wife_are_read(word, in_law):
    reading = _relative(word)

    assert reading.cue.near and reading.cue.in_law == in_law and not reading.maternal


def test_a_nephew_in_the_translations_spelling_is_for_the_reading_step():
    assert kin_read.wants("那位造方舟的人，他的姪兒是誰？", LEXICON)


@pytest.mark.parametrize("whom", [
    "誰的", "哪位的", "哪一個人的", "哪個人的", "什麼人的", "誰之", "哪一位族長的", "誰所生的", "誰的小"])
def test_each_way_of_asking_whose_relative_someone_is_turns_the_word_around(whom):
    cue = _relative("兒子", f"那位造方舟的人是{whom}兒子？").cue

    assert (cue.up, cue.down) == (1, 0)


@pytest.mark.parametrize("whom", ["誰的親生", "哪一位以色列王的"])
def test_whose_is_read_with_a_word_or_two_between(whom):
    cue = _relative("兒子", f"那位造方舟的人是{whom}兒子？").cue

    assert (cue.up, cue.down) == (1, 0)


@pytest.mark.parametrize("asked", [
    "是誰最小的兒子", "是誰的第八個兒子", "是誰年老時所生的兒子", "是誰和拉結所生的兒子", "是誰生的兒子",
    "是哪三個人的兒子", "是哪些人的兒子", "是哪一位在示劍作王的人的兒子", "是哪一位活了七百七十七歲的人的兒子"])
def test_whose_asked_in_a_way_that_is_not_read_walks_neither_way(asked):
    """A card walked the wrong way answers the opposite question; no card is what r14 gives."""
    assert _relative("兒子", f"那位造方舟的人{asked}？").skip_reason == kin_read.NO_WORD


def test_a_word_the_same_from_either_end_is_read_however_it_is_asked():
    assert _relative("妻子", "那位造方舟的人是誰最愛的妻子？").cue.side


@pytest.mark.parametrize("question", [
    "哪一位是那位造方舟的人的兒子？", "誰是那位造方舟的人的兒子？", "那位造方舟的人，他的兒子是誰？",
    "那位造方舟的人，他的兒子是哪一位的父親？", "誰是那位造方舟的人的第二個兒子？", "那位造方舟的人有哪些兒子？",
    "那位造方舟的人的哪一個兒子作了王？", "那位造方舟的人是誰的兒子？他的兒子又是誰？",
    "那位造方舟的人是屬誰的？兒子又是誰？", "那位造方舟的人住在哪裏，他的兒子是誰？"])
def test_a_question_that_asks_who_the_relative_is_leaves_the_word_as_it_is(question):
    cue = _relative("兒子", question).cue

    assert (cue.up, cue.down) == (0, 1)


def test_the_last_place_the_word_stands_is_where_it_is_asked():
    cue = _relative("兒子", "那位造方舟的人有三個兒子，他自己又是誰的兒子？").cue

    assert (cue.up, cue.down) == (1, 0)
