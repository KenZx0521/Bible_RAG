"""Post-generation checks through the public query endpoint."""
import json

import pytest

from test_graph_stage import _ask, _family, http, served
from utils import generator, llm


@pytest.fixture
def verify_query(http, monkeypatch):
    client, seen = http

    class Model:
        async def chat(self, messages, **kwargs):
            seen["chats"].append(messages)
            return seen["draft"]

        async def chat_json(self, **kwargs):
            seen["reads"].append(kwargs)
            if isinstance(seen["reading"], Exception):
                raise seen["reading"]
            return json.dumps(seen["reading"], ensure_ascii=False)

    monkeypatch.setattr(generator, "get_llm_client", Model)
    monkeypatch.setattr(llm, "get_llm_client", Model)

    def ask(question, draft, *texts, **flags):
        seen["draft"] = draft
        _family(monkeypatch, ["志明", "子昂", "小玲", "以蘭", "以琳", "明德"], {"kin_persons": []},
                {f"gen.1.{n}": f"**{n}** {text}" for n, text in enumerate(texts, 1)})
        options = dict(use_answer_verify=True, use_graph=False, use_keyword_slot=False, graph_strategies=[])
        result = _ask(client, question, **(options | flags))
        assert result.status_code == 200
        return result.json()

    return ask, seen


def test_relocates_a_unique_literal_quote_without_another_call(verify_query):
    ask, seen = verify_query
    draft = "他回城。「志明回到城裏。」【創世記 1:9】"
    body = ask("志明去了哪裏？", draft, "小玲進了城。", "志明回到城裏。")
    assert body["answer"] == "他回城。「志明回到城裏。」【創世記 1:2】"
    assert body["retrieval_stats"]["answer_verification"]["units"] == ["gen.1.2"]
    assert len(seen["chats"]) == 1 and not seen["reads"]


def test_counts_links_in_the_requested_direction_and_names_the_middle(verify_query):
    ask, seen = verify_query
    body = ask("從志明傳到小玲共有幾代？請按這個方向列出中間的人。", "由小玲到志明共三代。",
               "小玲是子昂的女兒；", "子昂是志明的兒子。")
    assert "志明 → 子昂 → 小玲" in body["answer"]
    assert "相隔兩代" in body["answer"] and "三代" not in body["answer"]
    assert all(c in body["answer"] for c in ["【創世記 1:1】", "【創世記 1:2】"])
    assert not seen["reads"]


def test_names_of_children_are_bound_to_each_requested_verse(verify_query):
    ask, seen = verify_query
    body = ask("《創世記》一章一節和二節都提到志明。這兩處各說志明是誰的父親？",
               "志明的父親是明德。", "子昂是志明的兒子；志明是明德的兒子。", "以蘭是志明的女兒。")
    assert body["answer"] == "志明是子昂的父親。【創世記 1:1】\n志明是以蘭的父親。【創世記 1:2】"
    assert not seen["reads"]


def test_bad_chapter_and_adjacent_verse_are_checked_separately(verify_query):
    ask, seen = verify_query
    body = ask("志明做了甚麼？", "創世記第99章中，志明回到家裏。（創世記 第1章 2節）",
               "當夜，志明回到家裏。", "小玲去找她的哥哥。")
    assert body["answer"] == "創世記第1章中，志明回到家裏。（創世記 1:1）"
    assert not seen["reads"]


def test_regeneration_must_answer_each_part_from_its_own_verse(verify_query):
    ask, seen = verify_query
    seen["reading"] = {"parts": [{"verse": 1, "span": "以蘭"}, {"verse": 2, "span": "南城"}]}
    body = ask("志明差遣了誰？他到哪裏去？", "志明差遣以蘭。第二問經文未提及。",
               "志明差遣以蘭。", "以蘭就去了南城。")
    assert body["answer"] == "（1）以蘭【創世記 1:1】\n（2）南城【創世記 1:2】"
    assert len(seen["reads"]) == 1
    assert body["retrieval_stats"]["answer_verification"]["status"] == "regenerated"


def test_name_disagrees_with_both_the_genealogy_and_the_quote(verify_query):
    ask, seen = verify_query
    text = "志明的孫子、以蘭的兒子先知子昂，來到這裏。"
    draft = f"志明比子昂高兩輩。中間一代的名字是以琳。\n【創世記 1:1】「{text}」"
    body = ask("志明比子昂高幾輩？中間一代叫甚麼名字？", draft, text)
    assert "名字是以蘭。" in body["answer"] and "以琳" not in body["answer"]
    assert not seen["reads"]


def test_citation_never_binds_to_the_previous_line(verify_query):
    ask, seen = verify_query
    draft = "【創世記 1:1】「志明回到家裏。」\n* 【創世記 1:2】「子昂回到家裏。」"
    body = ask("兩人回家了嗎？", draft, "志明回到家裏。", "子昂回到家裏。")
    assert body["answer"] == draft


@pytest.mark.parametrize("response", [
    TimeoutError(), {"parts": []}, {"parts": [{"verse": 1, "span": "以蘭"}]},
    {"parts": [{"verse": 1, "span": "以蘭"}, {"verse": 3, "span": "南城"}]},
    {"parts": [{"verse": 1, "span": "以蘭"}, {"verse": 2, "span": "北城"}]},
    {"parts": [{"verse": 1, "span": "以蘭"}, {"verse": 2, "span": "以蘭"}]},
    {"parts": [{"verse": 1, "span": "以蘭"}, {"verse": 3, "span": "東城"}]},
])
def test_invalid_incomplete_or_disconnected_revisions_preserve_draft(verify_query, response):
    ask, seen = verify_query
    seen["reading"] = response
    draft = "志明差遣以蘭。第二問未提及。"
    body = ask("志明差遣了誰？他到哪裏去？", draft, "志明差遣以蘭。", "以蘭就去了南城。", "明德去了東城。")
    assert body["answer"] == draft and len(seen["reads"]) == 1


@pytest.mark.parametrize("question", ["志明的祖母是誰？", "志明的父親的母親叫甚麼？", "志明的奶奶是誰？"])
def test_one_direct_parent_cannot_answer_a_second_generation_question(verify_query, question):
    ask, seen = verify_query
    seen["reading"] = {"parts": [{"verse": 1, "span": "以蘭"}]}
    body = ask(question, "無法確認。", "志明的母親名叫以蘭。")
    assert body["answer"] == "無法確認。" and not seen["reads"]


def test_count_repeated_birth_records_once_and_render_in_ascending_order(verify_query):
    ask, seen = verify_query
    body = ask("從子昂往上數幾代才到明德？請從子昂的父親開始，依次說出中間的人。", "志明 → 明德。",
               "明德活到三十歲，生了志明。", "明德生志明之後又活了六十年，並且生兒養女。",
               "志明活到二十五歲，生了子昂。")
    assert "子昂 → 志明 → 明德" in body["answer"] and "相隔兩代" in body["answer"]
    assert "【創世記 1:1】" in body["answer"] and "【創世記 1:3】" in body["answer"]
    assert not seen["reads"]


def test_regeneration_cannot_reverse_a_parent_link(verify_query):
    ask, seen = verify_query
    seen["reading"] = {"parts": [{"verse": 1, "span": "子昂"}, {"verse": 2, "span": "明德"}]}
    draft = "子昂回到家，父名未提及。"
    body = ask("回到家裏的人是誰？他父親叫甚麼？", draft, "子昂回到家裏。", "明德是子昂的兒子。")
    assert body["answer"] == draft and len(seen["reads"]) == 1


def test_recover_two_ordered_names_from_one_explicit_clause(verify_query):
    ask, seen = verify_query
    seen["reading"] = {"parts": [{"verse": 1, "span": "子昂"}, {"verse": 1, "span": "志明"}]}
    body = ask("有一位父親和女兒們一起回家。這位父親叫甚麼，他自己又是誰的兒子？",
               "父親是志明，他的父親無法得知。", "城中有志明的兒子子昂和他的女兒們一同回家。")
    assert body["answer"] == "（1）子昂【創世記 1:1】\n（2）志明【創世記 1:1】"
    assert len(seen["reads"]) == 1


def test_impossible_chapter_is_only_converted_with_a_unique_literal_anchor(verify_query):
    ask, seen = verify_query
    draft = "在創世記第99章中，志明和子昂從北方歸回。"
    only = ask("志明回來了嗎？", draft, "他們從北方歸回。")
    assert only["answer"] == "在創世記 1:1中，志明和子昂從北方歸回。"
    duplicate = ask("志明回來了嗎？", draft, "他們從北方歸回。", "他也從北方歸回。")
    assert duplicate["answer"] == draft and not seen["reads"]


def test_a_parent_prefix_in_a_name_is_separated_only_when_both_parts_agree(verify_query):
    ask, seen = verify_query
    seen["reading"] = {"parts": [{"verse": 1, "span": "志明的兒子子昂"}, {"verse": 1, "span": "志明"}]}
    body = ask("回家的人是誰？他的父親叫甚麼？", "父親無法得知。", "志明的兒子子昂回家。")
    assert body["answer"] == "（1）子昂【創世記 1:1】\n（2）志明【創世記 1:1】"


def test_repeated_child_is_resolved_only_by_an_explicit_pedigree(verify_query):
    ask, seen = verify_query
    seen["reading"] = {"parts": [{"verse": 1, "span": "子昂"}, {"verse": 2, "span": "子昂"}]}
    body = ask("回家的人是誰？他父親叫甚麼？", "子昂回家，父親未提及。", "子昂回家。",
               "城中有明德的孫子、志明的兒子子昂。")
    assert body["answer"] == "（1）子昂【創世記 1:1】\n（2）志明【創世記 1:2】"
    assert len(seen["reads"]) == 1


def test_book_scope_and_conflicting_generations_preserve_the_draft(verify_query):
    ask, seen = verify_query
    draft = "資料不足以核對。"
    query = "志明比子昂高幾輩？"
    a = "志明的兒子是明德；明德的兒子是子昂。"
    b = "志明的兒子是子昂。"
    for q, texts in [("《出埃及記》裏，" + query, [a]), (query, [a, b]),
                     (query + "他還去了哪裏？", [a]), (query, [a, "明德不是志明的兒子。"])]:
        assert ask(q, draft, *texts)["answer"] == draft
    assert not seen["reads"]


@pytest.mark.parametrize("question", ["志明差遣了誰？", "只看《創世記》一章一節，明德差遣了誰？"])
def test_literal_span_must_also_match_the_subject_and_scope(verify_query, question):
    ask, seen = verify_query
    seen["reading"] = {"parts": [{"verse": 2, "span": "子昂"}]}
    body = ask(question, "經文未提及。", "志明回家。", "明德差遣了子昂。")
    assert body["answer"] == "經文未提及。"


def test_verification_is_opt_in_and_bypasses_retrieval_only_and_proved_answers(verify_query):
    ask, seen = verify_query
    args = ("子昂是志明的誰？", "「志明的兒子子昂。」【創世記 1:9】", "志明的兒子子昂。")
    ordinary = ask(*args, use_answer_verify=False)
    only = ask(*args, retrieval_only=True)
    proved = ask(*args, use_graph=True, graph_strategies=["kin_card"], use_grounded_answer=True)
    assert ordinary["answer"] == args[1] and not only["answer"]
    assert all(b["retrieval_stats"]["answer_verification"] is None for b in (ordinary, only, proved))
    assert "子昂是志明的兒子" in proved["answer"]
    assert len(seen["chats"]) == 1 and not seen["reads"]


def test_child_name_is_not_joined_to_a_following_relative_clause(verify_query):
    ask, seen = verify_query
    seen["reading"] = {"parts": [{"verse": 1, "span": "子昂"}, {"verse": 2, "span": "子昂"}]}
    body = ask("做桌子的人是誰？他父親叫甚麼？", "子昂做桌子，父親未提及。", "子昂做了桌子。",
               "這是明德的孫子、志明的兒子子昂所造的銅壇。")
    assert body["answer"] == "（1）子昂【創世記 1:1】\n（2）志明【創世記 1:2】"
