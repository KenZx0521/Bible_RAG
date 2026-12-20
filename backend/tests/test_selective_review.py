"""Selective evidence review through POST /api/v1/query."""
import pytest

from test_answer_verify import http, served, verify_query


def test_an_alias_in_a_cited_list_needs_an_explicit_decision(verify_query):
    ask, seen = verify_query
    draft = "記載為「稱呼子昂的志明」，同行的是小玲。（創世記 第1章 1節）"
    body = ask("子昂和志明是同一人嗎？同行的是誰？", draft,
               "稱呼子昂的志明，與小玲同行。", use_answer_verify=False,
               use_entity_resolution=True, use_selective_review=True)
    assert "子昂和志明是同一人" in body["answer"]
    assert draft in body["answer"] and "【創世記 1:1】" in body["answer"]
    assert body["retrieval_stats"]["evidence_review"]["units"] == ["gen.1.1"]
    assert not seen["reads"]


def test_two_separately_qualified_entries_in_a_cited_roster(verify_query):
    ask, seen = verify_query
    draft = "名單有「明德的兒子志明」和「守門的南城人志明」。（創世記 1:1）後者來自南城。"
    body = ask("名單中，明德的兒子志明與守門的志明是同一個人嗎？後者來自何地？",
               draft, "明德的兒子志明，和守門的南城人志明。", use_answer_verify=False,
               use_entity_resolution=True, use_selective_review=True)
    assert "不是同一人" in body["answer"] and draft in body["answer"]
    assert not seen["reads"]


@pytest.mark.parametrize("draft", [
    "志明去了南城【創世記 1:1】，小玲去了北城（創世記 第1章 2節）。",
    "志明與小玲不是同一人。【創世記 1:1】小玲住在北城。【創世記 1:2】",
])
def test_cited_fields_can_skip_an_extra_read_without_claiming_verification(verify_query, draft):
    ask, seen = verify_query
    question = "志明與小玲是同一人嗎？小玲住哪裏？" if "同一" in draft else "志明去了哪裏？小玲去了哪裏？"
    body = ask(question, draft, "志明去了南城。", "小玲去了北城。", use_answer_verify=False,
               use_subquestion_check=True, use_entity_resolution=True, use_selective_review=True)
    assert not seen["reads"] and body["answer"] == draft
    review = body["retrieval_stats"]["evidence_review"]
    assert review["status"] == "skipped" and review["calls"] == 0
    assert review["method"] == "citation_screen"


def test_same_number_in_adjacent_chapter_needs_a_unique_local_text_match(verify_query):
    ask, seen = verify_query
    draft = "志明是祭司（創世記 第1章 1節）。\n他住在南城的東門（創世記 第2章 2節）。"
    body = ask("按《創世記》第一章，志明做甚麼？他住在哪裏？", draft,
               "志明是祭司。", "他住在南城的東門。", use_answer_verify=False,
               use_subquestion_check=True, use_selective_review=True)
    assert body["answer"] == draft.replace("第2章", "第1章")
    assert body["retrieval_stats"]["evidence_review"]["units"] == ["gen.1.2"]
    assert not seen["reads"]


def test_an_alias_alone_cannot_settle_the_other_request(verify_query):
    ask, seen = verify_query
    draft = "記載為「稱呼子昂的志明」。（創世記 第1章 1節）"
    body = ask("子昂和志明是同一人嗎？同行的是誰？", draft,
               "稱呼子昂的志明，與小玲同行。", use_answer_verify=False,
               use_entity_resolution=True, use_selective_review=True)
    assert body["answer"] == draft
    assert seen["reads"]


@pytest.mark.parametrize("verse,draft", [
    ("志明又叫子昂，吩咐他回去。", "經文寫「志明又叫子昂」。【創世記 1:1】"),
    ("志明不可稱呼子昂的志明。", "稱呼子昂的志明。【創世記 1:1】"),
    ("志明又名子昂。", "經文寫「志明又名子昂」。【創世記 1:2】"),
    ("志明又名子昂。", "志明又名子昂，無法判定。【創世記 1:1】"),
    ("志明和子昂同行。", "文中記載志明和子昂同行。【創世記 1:1】"),
    ("志明又名子昂。", "志明又名子昂，但兩人不同。【創世記 1:1】"),
])
def test_ambiguous_or_conflicting_aliases_are_not_completed(verify_query, verse, draft):
    ask, _ = verify_query
    body = ask("志明與子昂是同一人嗎？", draft, verse, "小玲在南城。",
               use_answer_verify=False, use_entity_resolution=True, use_selective_review=True)
    assert body["answer"] == draft


@pytest.mark.parametrize("question,other", [
    ("志明住在哪裏？他住了幾年？", "他在那裏住了三年。"),
    ("按《創世記》第一章，志明住在哪裏？他住了幾年？", "他住在南城的東門。"),
])
def test_chapter_is_retained_without_scope_or_unique_support(verify_query, question, other):
    ask, _ = verify_query
    draft = "他住在南城的東門（創世記 第2章 2節）。"
    body = ask(question, draft, other, "他住在南城的東門。", use_answer_verify=False,
               use_subquestion_check=True, use_selective_review=True)
    assert body["answer"] == draft


def test_selective_mode_alone_does_not_enable_review(verify_query):
    ask, seen = verify_query
    draft = "志明又名子昂。【創世記 1:1】"
    body = ask("志明和子昂是同一人嗎？", draft, "志明又名子昂。",
               use_answer_verify=False, use_selective_review=True)
    assert not seen["reads"] and body["answer"] == draft
    assert not body["retrieval_stats"].get("evidence_review")
