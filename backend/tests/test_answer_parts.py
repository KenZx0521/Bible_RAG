"""Structured answer checks at /api/v1/query, independent of retrieval and model noise."""
import pytest

from test_answer_verify import verify_query, http, served


@pytest.fixture
def parts(verify_query):
    ask, seen = verify_query

    def run(*args, **kwargs):
        return ask(*args, **({"use_answer_parts": True} | kwargs))

    return run, seen


def test_age_can_be_proved_by_sibling_word_without_birth_dates(parts):
    ask, seen = parts
    body = ask("志明和女先知小玲，誰年長？", "沒有兩人的年歲，無法判斷。",
               "志明的姊姊，女先知小玲，手裏拿着鼓。")
    assert "小玲比志明年長" in body["answer"]
    assert "【創世記 1:1】" in body["answer"]
    check = body["retrieval_stats"]["answer_parts"]
    assert check["status"] == "corrected"
    assert check["parts"][0]["kind"] == "age"
    assert len(seen["chats"]) == 1 and not seen["reads"]


@pytest.mark.parametrize("q,verse", [
    ("志明和小玲誰年長？她帶了甚麼？", "志明的姊姊小玲，手裏拿着鼓。"),
    ("志明和小玲誰年長，年歲相差多少？", "志明的姊姊小玲，手裏拿着鼓。"),
    ("《出埃及記》裡志明和小玲誰年長？", "志明的姊姊小玲拿着鼓。"),
    ("志明和小玲誰年長？", "他不是志明的哥哥小玲。"),
    ("志明和小玲誰年長？", "志明的妹妹小玲。小玲的弟弟志明。"),
])
def test_no_partial_or_ambiguous_takeover(parts, q, verse):
    ask, seen = parts
    body = ask(q, "證據不足，無法判斷。", verse)
    assert body["answer"] == "證據不足，無法判斷。"
    assert body["retrieval_stats"]["answer_parts"]["status"] != "corrected"


def test_count_and_intermediate_people_have_separate_requirements(parts):
    ask, seen = parts
    body = ask("小玲是明德的第幾代後人？從明德往下數，中間依次是誰？",
               "小玲是第一代，沒有中間人。", "明德的曾孫女、志明的孫女、子昂的女兒小玲。")
    checks = body["retrieval_stats"]["answer_parts"]["parts"]
    assert [p["kind"] for p in checks] == ["distance", "intermediate"]
    assert "相隔三代" in body["answer"]
    assert "中間依序為志明、子昂。" in body["answer"]
    assert "第一代" not in body["answer"] and "【創世記 1:1】" in body["answer"]
    assert not seen["reads"]


def test_named_descendant_can_continue_into_next_verse_with_reverse_list_order(parts):
    ask, _ = parts
    body = ask("明德和以蘭相隔幾代？從以蘭往上追溯，中間有哪些人？", "相隔兩代。",
               "有一人名叫子昂，是明德的孫子，志明的兒子，是個勇士。",
               "子昂有一個女兒，名叫以蘭。")
    assert "相隔三代" in body["answer"] and "中間依序為子昂、志明。" in body["answer"]
    assert all(ref in body["answer"] for ref in ("【創世記 1:1】", "【創世記 1:2】"))


@pytest.mark.parametrize("draft", [
    "志明、子昂。",
    "共三代，中間的人是志明、子昂、小玲。"
])
def test_endpoint_is_not_an_intermediate_and_list_length_is_not_an_answer(parts, draft):
    ask, _ = parts
    body = ask("從明德往下傳到小玲，兩人相隔幾代？請從明德的兒子開始，依序列出中間的人。",
               draft, "明德活到三十歲，生了志明。", "志明活到四十歲，生了子昂。", "子昂活到六十歲，生了小玲。")
    assert "相隔三代" in body["answer"] and "中間依序為志明、子昂。" in body["answer"]
    assert "志明、子昂、小玲" not in body["answer"]


def test_parent_question_is_not_answered_by_naming_the_childs_son(parts):
    ask, seen = parts
    body = ask("婦人給孩子起了甚麼名字？孩子的生父是誰？",
               "孩子叫子昂。子昂是明德的父親。【創世記 1:1】",
               "婦人就給孩子起名叫子昂。子昂是明德的父親。", "志明生子昂；子昂生明德。")
    checks = body["retrieval_stats"]["answer_parts"]["parts"]
    assert [(s["kind"], s["subject"]) for s in checks] == [("identity", "子昂"), ("father", "子昂")]
    assert "子昂的父親是志明" in body["answer"] and "明德" not in body["answer"]
    assert "【創世記 1:1】" in body["answer"] and "【創世記 1:2】" in body["answer"]
    assert not seen["reads"]


def test_affinity_uses_the_position_of_the_bride_and_groom(parts):
    ask, _ = parts
    verse = "後來子昂娶了明德兒子志明的女兒為妻。"
    body = ask("子昂娶妻後，應該怎麼稱呼志明？", "志明是新娘的父親。", verse)
    assert "志明是子昂的岳父" in body["answer"] and "【創世記 1:1】" in body["answer"]
    inverse = ask("志明該怎麼稱呼子昂？", "子昂是他的兒子。", verse)
    assert "子昂是志明的女婿" in inverse["answer"]


def test_unmatched_fact_is_kept_as_a_separate_unresolved_requirement(parts):
    ask, _ = parts
    draft = "小玲比志明年長。"
    body = ask("志明和小玲誰年長？她在哪裏出生？", draft, "志明的姊姊小玲，手裏拿着鼓。")
    plan = body["retrieval_stats"]["answer_parts"]
    assert body["answer"] == draft
    assert plan["status"] == "unresolved"
    assert [(s["kind"], s["state"]) for s in plan["parts"]] == [
        ("age", "matched"), ("place", "unresolved")]


@pytest.mark.parametrize("q", [
    "志明傳到小玲相隔幾代，兩人年齡差多少？",
    "志明到小玲傳了幾代？中間的人在哪裏出生？",
    "志明到小玲傳了幾代？中間有哪些人，又做過甚麼？",
    "小玲傳到志明相隔幾代？",
])
def test_direction_or_extra_request_blocks_an_incomplete_rewrite(parts, q):
    ask, _ = parts
    draft = "資料不足。"
    body = ask(q, draft, "志明生子昂；子昂生小玲。")
    assert body["answer"] == draft


@pytest.mark.parametrize("clause,answer", [
    ("明德的兒子志明上山。", "孫子"),
    ("明德的女兒小玲出嫁。", "外孫"),
])
def test_relationship_and_middle_person_use_the_same_parent_path(parts, clause, answer):
    ask, _ = parts
    middle = "志明" if "志明" in clause else "小玲"
    body = ask("子昂是明德的哪一輩後人？中間那一代叫甚麼名字？", "經文未明說。",
               clause, f"後來{middle}的兒子子昂回家。")
    assert f"子昂是明德的{answer}" in body["answer"]
    assert f"中間依序為{middle}。" in body["answer"]
    assert "【創世記 1:1】" in body["answer"] and "【創世記 1:2】" in body["answer"]


def test_explicit_open_list_can_settle_a_negative_count_question(parts):
    ask, _ = parts
    result = ask("《創世記》一章一節的婦女中，除了小玲，還有誰被點名？能知道婦女一共有幾人嗎？",
                 "小玲、以蘭、以及同行的婦女。", "小玲和以蘭，還有與她們在一處的婦女。")
    assert "以蘭" in result["answer"] and "無法確定" in result["answer"]
    assert "【創世記 1:1】" in result["answer"]
    assert [s["kind"] for s in result["retrieval_stats"]["answer_parts"]["parts"]] == ["identity", "quantity"]


def test_already_answered_count_and_list_are_preserved_verbatim(parts):
    ask, _ = parts
    draft = "相隔3代。中間每一代的人依序是志明、子昂。【創世記 1:1】"
    body = ask("明德到小玲傳了幾代？中間每一代的人依序叫什麼名字？",
               draft, "明德生志明；志明生子昂；子昂生小玲。")
    assert body["answer"] == draft
    assert body["retrieval_stats"]["answer_parts"]["status"] == "kept"


def test_a_list_of_brothers_and_their_sister_can_identify_a_paternal_aunt(parts):
    ask, _ = parts
    body = ask("子昂該怎麼稱呼小玲？", "無法確認。", "明德生以琳、志明，和他們的妹子小玲。",
               "志明的兒子是子昂、以蘭。")
    assert "小玲是子昂的姑" in body["answer"]
    assert "【創世記 1:1】" in body["answer"] and "【創世記 1:2】" in body["answer"]


@pytest.mark.parametrize("q", ["志明和子昂，哪一位比較年長？", "子昂是志明的哥哥還是弟弟？", "兩兄弟志明和子昂，誰是哥哥？"])
def test_age_and_directed_sibling_question_distinguish_younger_from_older(parts, q):
    ask, _ = parts
    body = ask(q, "無法確認。", "志明的弟弟子昂來到那裏。")
    assert "志明比子昂年長" in body["answer"] and "子昂是志明的弟弟" in body["answer"]


def test_count_applies_to_named_group_and_only_a_complete_range(parts):
    ask, _ = parts
    q = "《創世記》一章一至二節，除了小玲，還有誰被點名？可以知道婦女共有幾人嗎？"
    first = "她們回來告訴十二個僕人。"
    line = "小玲和以蘭，還有與她們在一處的婦女。"
    assert "無法確定" in ask(q, "小玲和以蘭。", first, line)["answer"]
    for verses in [(line,), ("全部婦女共三人。", line), ("婦女共有四位。", line)]:
        assert ask(q, "小玲和以蘭。", *verses)["answer"] == "小玲和以蘭。"


def test_quoting_the_right_relationship_does_not_validate_a_reversed_conclusion(parts):
    ask, _ = parts
    draft = "經文寫「小玲是志明的姊姊」。【創世記 1:1】所以志明比小玲年長。"
    body = ask("志明和小玲誰年長？", draft, "小玲是志明的姊姊。")
    assert "小玲比志明年長" in body["answer"] and "志明比小玲年長" not in body["answer"]
    assert body["retrieval_stats"]["answer_parts"]["parts"][0]["state"] == "conflict"


def test_follow_up_pronoun_keeps_the_original_spouse_subject_in_a_closed_verse(parts):
    ask, _ = parts
    q = "只看《創世記》一章一節，子昂的岳父是誰？那他的妻子叫甚麼名字？"
    draft = "岳父是志明，志明的妻子姓名未載。"
    result = ask(q, draft, "眾人與子昂結盟；因他是明德的兒子，志明的女婿。")
    assert "子昂的岳父是志明" in result["answer"] and "沒有交代子昂妻子的名字" in result["answer"]
    assert "志明的妻子" not in result["answer"]
    assert [p["subject"] for p in result["retrieval_stats"]["answer_parts"]["parts"]] == ["子昂", "子昂"]
    ambiguous = ask(q, draft, "子昂是志明的女婿。他的妻子名叫小玲。")
    assert ambiguous["answer"] == draft


def test_no_arbitrary_binding_of_a_second_person_or_a_negated_chain(parts):
    ask, _ = parts
    q = "從志明傳到子昂相隔幾代？中間有哪些人？"
    draft = "無法判斷。"
    for text in ("志明生小玲；小玲生子昂。小玲不是志明的女兒。",
                 "志明生小玲；小玲生子昂。志明生明德；明德生子昂。",
                 "志明生小玲；小玲生子昂。志明的兒子是子昂。"):
        assert ask(q, draft, text)["answer"] == draft
    opposite = ask("志明和小玲誰年長？", draft, "志明的姊姊小玲。", "小玲並不是志明的姊姊。")
    assert opposite["answer"] == draft


def test_default_retrieval_and_previously_proved_answers_are_untouched(parts):
    ask, seen = parts
    args = ("子昂是志明的誰？", "經文不足。", "志明的兒子子昂。")
    old = ask(*args, use_answer_parts=False)
    only = ask(*args, retrieval_only=True)
    proof = ask(*args, use_graph=True, graph_strategies=["kin_card"], use_grounded_answer=True)
    assert old["answer"] == args[1] and not only["answer"]
    assert "子昂是志明的兒子" in proof["answer"]
    assert all(b["retrieval_stats"]["answer_parts"] is None for b in (old, only, proof))
    assert len(seen["chats"]) == 1 and not seen["reads"]
