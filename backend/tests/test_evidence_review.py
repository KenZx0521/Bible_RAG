"""Exercise optional evidence checks at the public query boundary."""
import json
from unittest.mock import AsyncMock, Mock

import pytest

from utils import llm

from test_answer_verify import http, served, verify_query


def test_two_parent_records_in_one_chapter_are_kept_apart(verify_query):
    ask, seen = verify_query
    body = ask("明德的兒子志明和子昂的兒子志明是同一個人嗎？兩人各是誰的兒子？",
               "兩位都是明德的兒子。", "明德是志明的父親。", "子昂是志明的父親。",
               use_answer_verify=False, use_entity_resolution=True)
    assert "不同" in body["answer"]
    assert "明德" in body["answer"] and "子昂" in body["answer"]
    assert "【創世記 1:1】" in body["answer"] and "【創世記 1:2】" in body["answer"]
    assert body["retrieval_stats"]["evidence_review"]["status"] == "corrected"
    assert not seen["reads"]


def test_equal_names_without_separate_evidence_do_not_settle_identity(verify_query):
    ask, _ = verify_query
    body = ask("明德的兒子志明和子昂的兒子志明是同一個人嗎？", "無法確定。",
               "明德的兒子是志明。", "子昂的兒子是志明。", "子昂是志明的母親。",
               use_answer_verify=False, use_entity_resolution=True)
    assert body["answer"] == "無法確定。"


@pytest.fixture
def review(verify_query, monkeypatch):
    ask, _ = verify_query

    def call(question, draft, verses, *replies, **flags):
        model = Mock(chat_json=AsyncMock(side_effect=[
            reply if isinstance(reply, Exception) else json.dumps(reply, ensure_ascii=False)
            for reply in replies]))
        monkeypatch.setattr(llm, "get_llm_client", lambda: model)
        return ask(question, draft, *verses, use_answer_verify=False, **flags)

    return call


def test_occurrences_bound_to_independent_roles(review):
    proposal = {
        "identity": "different",
        "profiles": [{"name": "志明", "cue": "祭司", "verse": "創世記 1:1"},
                     {"name": "志明", "cue": "城門", "verse": "創世記 1:2"}],
        "parts": [{"index": 1, "answer": "兩人是不同的人。", "verses": ["創世記 1:1", "創世記 1:2"]},
                  {"index": 2, "answer": "父親分別是明德和子昂。", "verses": ["創世記 1:1", "創世記 1:2"]}]}
    body = review("祭司志明和看守城門的志明是同一人嗎？兩位的父親分別是誰？", "沒有記載。",
               ["祭司志明是明德的兒子。", "守城門的志明是子昂的兒子。"],
               proposal, {"supported": [1, 2], "draft": "missing", "identity_ok": True},
               use_entity_resolution=True)
    assert "不同" in body["answer"] and "子昂" in body["answer"]
    audit = body["retrieval_stats"]["evidence_review"]
    assert [p["unit"] for p in audit["profiles"]] == ["gen.1.1", "gen.1.2"]


@pytest.mark.parametrize("question", ["志明差遣誰？他去了哪裏？", "志明差遣誰，他又去了哪裏？"])
def test_each_answer_has_its_own_witness(review, question):
    proposal = {"identity": "none", "profiles": [], "parts": [
        {"index": 1, "answer": "以蘭", "verses": ["創世記 1:1"]},
        {"index": 2, "answer": "南城", "verses": ["創世記 1:2"]}]}
    body = review(question, "志明差遣以蘭。", ["志明差遣以蘭。", "以蘭進了南城。"],
                  proposal, {"supported": [1, 2], "draft": "missing", "identity_ok": True},
                  use_subquestion_check=True)
    assert body["answer"] == "（1）以蘭【創世記 1:1】\n（2）南城【創世記 1:2】"
    assert body["retrieval_stats"]["evidence_review"]["units"] == ["gen.1.1", "gen.1.2"]


def test_background_sentences_and_quoted_questions_are_not_extra_requests(review):
    data = {"identity": "none", "profiles": [], "parts": [
        {"index": 1, "answer": "子昂", "verses": ["創世記 1:1"]},
        {"index": 2, "answer": "南城", "verses": ["創世記 1:2"]}]}
    body = review("有幾個人進來。志明問「誰說的？」誰回答他？那人去了哪裏？", "無法判斷。",
                  ["子昂回答志明。", "子昂去了南城。"], data,
                  {"supported": [1, 2], "draft": "missing", "identity_ok": True},
                  use_subquestion_check=True)
    assert "子昂" in body["answer"] and "南城" in body["answer"]


def test_background_actor_and_namesake_in_a_different_family(verify_query):
    ask, _ = verify_query
    result = ask("家譜提到一位負責唱歌的志明。按他的家譜，明德是他的哪位長輩？", "志明是明德的孫子。",
                 "唱歌的志明。志明是子昂的兒子；子昂是明德的兒子；", "明德是以蘭的兒子。",
                 "子昂是以琳的兒子。", use_answer_verify=False, use_entity_resolution=True)
    assert "明德是志明的祖父" in result["answer"]
    assert result["retrieval_stats"]["evidence_review"]["units"] == ["gen.1.1", "gen.1.2"]


def test_full_verse_labels_keep_each_period_separate_from_the_total(review):
    data = {"identity": "none", "profiles": [], "parts": [
        {"index": 1, "answer": "三年", "verses": ["創世記 1:2"]},
        {"index": 2, "answer": "二年", "verses": ["創世記 1:3"]},
        {"index": 3, "answer": "五年", "verses": ["創世記 1:2", "創世記 1:3"]}]}
    body = review("志明在北城住幾年？後來在南城又過了幾年？前後合計幾年？",
                  "無法計算。", ["志明到了北城。", "志明在北城住了三年。", "他後來在南城又住了二年。"],
                  data, {"supported": [1, 2, 3], "draft": "missing", "identity_ok": True},
                  use_subquestion_check=True)
    assert "五年【創世記 1:2】【創世記 1:3】" in body["answer"]
    assert "1:1" not in body["answer"]


@pytest.mark.parametrize("answer, refs", [("北城", [2]), ("南城", [99]), ("南城", [1])])
def test_reviewer_cannot_approve_a_missing_place_or_bad_citation(review, answer, refs):
    data = {"identity": "none", "profiles": [], "parts": [
        {"index": 1, "answer": "以蘭", "verses": ["創世記 1:1"]},
        {"index": 2, "answer": answer, "verses": [f"創世記 1:{n}" for n in refs]}]}
    body = review("志明差遣誰？她去了哪裏？", "原答。", ["志明差遣以蘭。", "以蘭進了南城。"],
                  data, {"supported": [1, 2], "draft": "wrong", "identity_ok": True},
                  use_subquestion_check=True)
    assert body["answer"] == "原答。"


@pytest.mark.parametrize("total", ["六年", "五年"])
def test_sum_must_follow_both_cited_durations(review, total):
    proposal = {"identity": "none", "profiles": [], "parts": [
        {"index": 1, "answer": "三年", "verses": ["創世記 1:1"]},
        {"index": 2, "answer": "二年", "verses": ["創世記 1:2"]},
        {"index": 3, "answer": total, "verses": ["創世記 1:1", "創世記 1:2"]}]}
    body = review("志明在北城住幾年？後來在南城又住幾年？前後合計幾年？", "漏答。",
                  ["志明在北城住三年。", "志明在南城住二年。"], proposal,
                  {"supported": [1, 2, 3], "draft": "missing", "identity_ok": True},
                  use_subquestion_check=True)
    assert ("五年" in body["answer"]) == (total == "五年")
    assert "六年" not in body["answer"]


def test_parent_profiles_must_link_each_child_even_in_a_longer_list(review):
    proposal = {"identity": "different", "profiles": [
        {"name": "志明", "cue": "明德的兒子", "verse": "創世記 1:1"},
        {"name": "志明", "cue": "子昂的兒子", "verse": "創世記 1:2"}],
        "parts": [{"index": 1, "answer": "不同人。", "verses": ["創世記 1:1", "創世記 1:2"]},
                  {"index": 2, "answer": "明德和子昂（創世記 1:2）", "verses": ["創世記 1:1", "創世記 1:2"]}]}
    body = review("當時看守城門的志明，和負責歌唱的志明是不是同一人？各是誰的兒子？", "不知道。",
                  ["守城門的是明德的兒子志明。", "歌唱的是子昂的兒子志明。"], proposal,
                  {"supported": [1, 2], "identity_ok": True, "draft": "missing"},
                  use_entity_resolution=True)
    assert "明德" in body["answer"] and "子昂" in body["answer"]
    assert "不同" in body["answer"]
    assert "（創世記" not in body["answer"]


def test_unsupported_comparison_in_the_draft_is_a_missing_decision(review):
    proposal = {"identity": "different", "profiles": [
        {"name": "志明", "cue": "明德", "verse": "創世記 1:1"},
        {"name": "志明", "cue": "子昂", "verse": "創世記 1:2"}],
        "parts": [{"index": 1, "answer": "不是同一人。", "verses": ["創世記 1:1", "創世記 1:2"]}]}
    body = review("看守城門的志明和歌唱的志明是同一人嗎？", "無法確定是否是同一個人。",
                  ["守城門的是明德的兒子志明。", "歌唱的是子昂的兒子志明。"], proposal,
                  {"supported": [1], "identity_ok": True, "draft": "correct"}, use_entity_resolution=True)
    assert "不是同一人" in body["answer"]


def test_number_format_cannot_hide_a_missing_total(review):
    proposal = {"identity": "none", "profiles": [], "parts": [
        {"index": 1, "answer": "3年", "verses": ["創世記 1:1"]},
        {"index": 2, "answer": "2年", "verses": ["創世記 1:2"]},
        {"index": 3, "answer": "5年", "verses": ["創世記 1:1", "創世記 1:2"]}]}
    body = review("志明在北城住幾年？後來在南城又住幾年？前後合計幾年？", "先三年後兩年，無法計算合計年數。",
                  ["志明在北城住三年。", "志明在南城住二年。"], proposal,
                  {"supported": [1, 2, 3], "draft": "correct", "identity_ok": True},
                  use_subquestion_check=True)
    assert "5年" in body["answer"]


def test_verified_intervals_are_summed_without_a_literal_total_verse(review):
    data = {"identity": "none", "profiles": [], "parts": [
        {"index": 1, "answer": "三年", "verses": ["創世記 1:1"]},
        {"index": 2, "answer": "二年", "verses": ["創世記 1:2"]},
        {"index": 3, "answer": "五年", "verses": ["創世記 1:1", "創世記 1:2"]}]}
    body = review("在北城住了幾年？後來在南城又過了幾年？前後合計幾年？", "無法計算。",
                  ["他在北城住了三年。", "他在南城住了二年。"], data,
                  {"supported": [1, 2], "draft": "missing", "identity_ok": False},
                  use_subquestion_check=True)
    assert "五年" in body["answer"]
    assert body["retrieval_stats"]["evidence_review"]["parts"][-1]["proof"] == "sum"


def test_city_does_not_answer_which_region_the_city_is_in(review):
    data = {"identity": "none", "profiles": [], "parts": [
        {"index": 1, "answer": "南城人", "verses": ["創世記 1:1"]},
        {"index": 2, "answer": "南城", "verses": ["創世記 1:1"]}]}
    body = review("志明是哪裏人？他的家鄉在哪個地區？", "無法判斷。", ["志明是南城人。"],
                  data, {"supported": [1, 2], "draft": "wrong", "identity_ok": True},
                  use_subquestion_check=True)
    assert body["answer"] == "無法判斷。"


@pytest.mark.parametrize("flags", [{}, {"use_subquestion_check": True, "semantic_only": True},
                                   {"use_entity_resolution": True, "retrieval_only": True}])
def test_ordinary_and_read_only_requests_do_not_run_review(verify_query, flags):
    ask, seen = verify_query
    row = ask("志明和另一位志明是同一人嗎？他住在哪裏？", "原文。", "志明住在南城。",
              use_answer_verify=False, **flags)
    assert row["retrieval_stats"].get("evidence_review") is None
    assert not seen["reads"]


@pytest.mark.parametrize("reply", [TimeoutError(), {}, {"identity": "none", "profiles": [], "parts": []},
    {"identity": "none", "profiles": [], "parts": [
        {"index": 1, "answer": "志明", "verses": ["創世記 1:1"]},
        {"index": 1, "answer": "南城", "verses": ["創世記 1:2"]}]}])
def test_incomplete_unavailable_or_repeated_fields_preserve_the_draft(review, reply):
    row = review("誰回來了？他去了哪裏？", "原文。", ["志明回來了。", "他去了南城。"],
                 reply, use_subquestion_check=True)
    assert row["answer"] == "原文。"
    assert row["retrieval_stats"]["evidence_review"]["status"] in ("incomplete", "invalid", "unavailable")


@pytest.mark.parametrize("verdict", [TimeoutError(), {"supported": [1], "identity_ok": True, "draft": "missing"},
                                      {"supported": [1, 2], "identity_ok": True, "draft": "correct"},
                                      {"supported": [1, 2, 2], "identity_ok": True, "draft": "wrong"}])
def test_unconfirmed_or_duplicate_checks_do_not_replace_original(review, verdict):
    parts = [{"index": 1, "answer": "子昂", "verses": ["創世記 1:1"]},
             {"index": 2, "answer": "南城", "verses": ["創世記 1:2"]}]
    row = review("誰回來了？他去了哪裏？", "原文。", ["子昂回來了。", "他去了南城。"],
                 {"identity": "none", "profiles": [], "parts": parts}, verdict, use_subquestion_check=True)
    assert row["answer"] == "原文。"


def test_repeated_name_alone_is_not_proof_of_same_identity(review):
    data = {"identity": "same", "profiles": [
        {"name": "志明", "cue": "北城", "verse": "創世記 1:1"},
        {"name": "志明", "cue": "南城", "verse": "創世記 1:2"}],
        "parts": [{"index": 1, "answer": "是同一人。", "verses": ["創世記 1:1", "創世記 1:2"]}]}
    row = review("到北城的志明和到南城的志明是同一人嗎？", "無法判斷。",
                 ["志明到了北城。", "志明到了南城。"], data,
                 {"supported": [1], "identity_ok": True, "draft": "wrong"}, use_entity_resolution=True)
    assert row["answer"] == "無法判斷。"
