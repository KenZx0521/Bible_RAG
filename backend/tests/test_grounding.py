"""Verified local kinship and citation handling at the query interface."""
import pytest

from test_graph_stage import _ask, _family, http, served
from utils import grounding


@pytest.fixture
def ask_grounded(http, monkeypatch):
    client, seen = http

    class Answer:
        async def chat(self, messages, **kwargs):
            seen["chats"].append(messages)
            return seen.get("draft", "不足以確認。")

    monkeypatch.setattr(grounding, "get_llm_client", Answer)

    def ask(question, *texts, **options):
        _family(monkeypatch, ["志明", "子昂", "小玲", "以蘭"], {"kin_persons": []},
                {f"gen.1.{n}": f"**{n}** {text}" for n, text in enumerate(texts, 1)})
        flags = dict(use_grounded_answer=True, graph_strategies=["kin_card"], use_keyword_slot=False)
        response = _ask(client, question, **(flags | options))
        assert response.status_code == 200
        return response.json()

    return ask, seen


def test_conflicting_generations_do_not_settle_a_directed_question(ask_grounded):
    ask, seen = ask_grounded
    body = ask("子昂是志明的甚麼人？", "志明的兒子子昂。", "子昂的兒子志明。")
    assert body["retrieval_stats"]["grounding"]["method"] == "generated"
    assert seen["chats"]


def test_direction_and_exact_source_are_preserved(ask_grounded):
    ask, seen = ask_grounded
    text = "以蘭的兒子是志明、子昂；他們的妹子名叫小玲。"
    for question, conclusion in (("小玲是子昂的誰？", "小玲是子昂的妹妹。"),
                                  ("子昂是小玲的甚麼人？", "子昂是小玲的哥哥。")):
        result = ask(question, text)
        assert result["answer"] == f"「{text}」【創世記 1:1】\n\n答案：{conclusion}"
        assert result["aux_card"]["evidence"] == ["gen.1.1"]
        assert not seen["chats"]


@pytest.mark.parametrize("question,text", [
    ("子昂是志明的誰？他後來住在哪裏？", "志明的兒子子昂。"),
    ("子昂是志明的誰？", "志明和子昂到那裏。"),
    ("子昂是志明的誰？", "子昂不是志明的兒子。"),
    ("子昂是志明的誰？", "以蘭的兒子志明、子昂。"),
    ("子昂和志明誰年長？", "以蘭的兒子是志明、子昂。"),
])
def test_incomplete_proof_does_not_override_generation(ask_grounded, question, text):
    ask, seen = ask_grounded
    body = ask(question, text)
    assert body["retrieval_stats"]["grounding"]["method"] == "generated"
    assert seen["chats"]


def test_recover_unique_quote_but_reject_duplicates_and_invented_evidence(ask_grounded):
    ask, seen = ask_grounded
    seen["draft"] = ("他們回城【創世記 1:7｜眾人都回到城裏】。"
                     "他們出發【創世記 1:7｜他們一同出發】。"
                     "他們走路【創世記 1:2｜文中沒有這句話】。")
    body = ask("他們最後在哪裏？", "他們一同出發，眾人都回到城裏。", "他們一同出發，離開家鄉。")
    assert body["retrieval_stats"]["grounding"]["citations"] == dict(
        matched=0, relocated=1, label_only=0, rejected=2)
    assert body["answer"].count("〔引文未核實〕") == 2
    assert "【創世記 1:1】" in body["answer"]
    assert "1:7" not in body["answer"]
    assert all(s["context"] in seen["chats"][0][-1]["content"] for s in body["sources"])


def test_retrieval_only_never_generates_and_default_does_not_enable_grounding(ask_grounded):
    ask, seen = ask_grounded
    text = "志明的兒子子昂。"
    only = ask("子昂是志明的誰？", text, retrieval_only=True)
    assert not only["answer"] and not seen["chats"]
    assert only["retrieval_stats"]["grounding"] is None
    ordinary = ask("子昂是志明的誰？", text, use_grounded_answer=False)
    assert ordinary["retrieval_stats"]["grounding"] is None
    assert ordinary["answer"] == "答案：基士"


def test_negative_evidence_elsewhere_cannot_be_discarded(ask_grounded):
    ask, seen = ask_grounded
    body = ask("子昂是志明的誰？", "志明的兒子子昂。", "子昂不是志明的兒子。")
    assert body["retrieval_stats"]["grounding"]["method"] == "generated"


def test_local_only_keeps_the_original_generator_and_has_no_extra_retrieval(ask_grounded):
    ask, seen = ask_grounded
    options = dict(use_grounded_answer=False, use_local_kin=True)
    text = "志明的兒子子昂。"
    proved = ask("子昂是志明的誰？", text, **options)
    assert proved["answer"].endswith("答案：子昂是志明的兒子。")
    assert not seen["chats"]
    assert proved["retrieval_stats"]["grounding"] == {"method": "local", "added": []}
    unclear = ask("子昂是志明的誰？", text, "子昂的兒子志明。", **options)
    assert unclear["answer"] == "答案：基士"
    assert not unclear["retrieval_stats"]["grounding"]
    assert len(seen["chats"]) == 1
