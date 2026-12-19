"""End-to-end semantic planning at the public query interface."""
import pytest

from test_answer_verify import http, served, verify_query


@pytest.fixture
def planned(verify_query):
    query, seen = verify_query

    def ask(question, plan, draft, *verses, **opts):
        seen["reading"] = plan
        return query(question, draft, *verses,
                     **({"use_answer_verify": False, "use_semantic_plan": True} | opts))

    return ask, seen


def test_planner_selects_the_pair_not_a_character_in_the_introduction(planned):
    ask, seen = planned
    q = "以琳出席慶典。從子昂一路往上追溯，多少代才到明德？請依次列出中間人物。"
    plan = dict(subject="子昂", target="明德", event="以琳出席慶典", tasks=["distance", "middle"], order="up")
    result = ask(q, plan, "隔了兩代，只有志明。", "明德生志明；志明生小玲；", "小玲生子昂。")
    assert "相隔三代" in result["answer"] and "小玲、志明" in result["answer"]
    assert all(f"【創世記 1:{n}】" in result["answer"] for n in (1, 2))
    audit = result["retrieval_stats"]["semantic_plan"]
    assert audit["status"] == "corrected" and audit["background"] == ["以琳"]
    assert len(seen["reads"]) == 1 and "隔了兩代" not in str(seen["reads"])


@pytest.mark.parametrize("override,extra", [
    ({"order":"down"}, ""),
    ({"subject":"以琳"}, ""),
    ({"subject":"以蘭"}, ""),
    ({"subject":"明德", "target":"子昂"}, ""),
    ({"event":"沒提過的事"}, ""),
    ({"tasks":["distance"]}, ""),
    ({}, "另外他當時幾歲？"),
    ({}, "又是在什麼地方？"),
    ({}, "還有哪些兄弟？"),
    ({"tasks":["distance","other"]}, ""),
])
def test_bad_or_incomplete_proposals_never_replace_the_answer(planned, override, extra):
    ask, _ = planned
    q = "以琳出席慶典。從子昂一路往上追溯，多少代才到明德？請依次列出中間人物。" + extra
    plan = dict(subject="子昂", target="明德", event="以琳出席慶典", tasks=["distance", "middle"], order="up")
    body = ask(q, plan | override, "保留原答。", "明德生志明；志明生小玲；", "小玲生子昂。")
    assert body["answer"] == "保留原答。"
    trace = body["retrieval_stats"]["semantic_plan"]
    if extra:
        assert trace["status"] == "skip" and not trace["called"]
    else:
        assert trace["called"] and trace["status"] in {"rejected", "unresolved"}


def test_paraphrased_title_and_inverse_question_share_one_verified_path(planned):
    ask, _ = planned
    plan = dict(subject="子昂", target="小玲", event="", tasks=["title"], order="none")
    lines = ("子昂的父親是志明。", "小玲是志明的姊姊。")
    for q in ("從爸爸這邊論親，子昂應該叫小玲什麼？", "小玲算是子昂的哪一位親屬？"):
        body = ask(q, plan, "他們是親人。", *lines)
        assert "小玲是子昂的姑姑" in body["answer"]
        assert "【創世記 1:1】" in body["answer"] and "【創世記 1:2】" in body["answer"]
    for q in ("小玲應該叫子昂什麼？", "從媽媽這邊論親，子昂應該叫小玲什麼？",
              "子昂應該叫小玲什麼，又要去哪裡？", "子昂是小玲的什麼人？"):
        assert ask(q, plan, "保留。", *lines)["answer"] == "保留。"


def test_an_appositive_sister_and_a_list_of_sons_form_a_two_edge_path(planned):
    ask, _ = planned
    q = "談到子昂，他應該叫小玲什麼呢？"
    plan = dict(subject="子昂", target="小玲", event="", tasks=["title"], order="none")
    verse = "明德的兒子是志明、以琳，他們的妹子名叫小玲。"
    child = "志明的兒子是子昂、以蘭，共二人。"
    body = ask(q, plan, "父親的妹妹。", verse, child)
    assert "小玲是子昂的姑姑" in body["answer"]
    assert all(f"【創世記 1:{n}】" in body["answer"] for n in (1, 2))
    for bad in [("明德的兒子是志明、以琳。", child), (verse, "以蘭的兒子是子昂。"),
                (verse, child, "子昂的父親是以蘭。")]:
        assert ask(q, plan, "待查。", *bad)["answer"] == "待查。"


@pytest.mark.parametrize("style", ["誰年長", "哪個年紀比較大", "誰是哥哥", "年紀小的是哪位"])
def test_semantic_age_lookup_requires_explicit_rank_not_just_order(planned, style):
    ask, _ = planned
    q = f"小玲去求情。子昂和志明這對兄弟，{style}？"
    plan = dict(subject="子昂", target="志明", event="小玲去求情", tasks=["age"], order="none")
    draft = "經文沒有年齡。"
    result = ask(q, plan, draft, "小玲對子昂說：「求你把田給志明。」", "子昂回答她說：「他是我的哥哥。」")
    assert "志明比子昂年長" in result["answer"]
    assert all(f"【創世記 1:{n}】" in result["answer"] for n in (1, 2))
    for first in ("明德的兒子是志明、子昂。", "小玲對子昂說：「求你把田給志明和以琳。」",
                  "以琳對子昂說：「求你把田給志明。」"):
        assert ask(q, plan, draft, first, "子昂回答她說：「他是我的哥哥。」")["answer"] == draft


def test_mixed_parent_and_child_query_needs_both_directions(planned):
    ask, _ = planned
    q = "子昂的爸爸叫甚麼名字？子昂又生了誰？"
    plan = dict(subject="子昂", target="", event="", tasks=["father","child"], order="none")
    verses = ("志明是子昂的父親。", "子昂的兒子是以琳。")
    draft = "子昂的父親是以琳。"
    body = ask(q, plan, draft, *verses)
    assert "子昂的父親是志明。【創世記 1:1】" in body["answer"]
    assert "子昂的兒子是以琳。【創世記 1:2】" in body["answer"]
    for bad in [verses[:1], (*verses,"子昂的女兒是小玲。"), ("子昂是志明的父親。", verses[1])]:
        assert ask(q, plan, draft, *bad)["answer"] == draft
    assert ask(q, plan | {"tasks":["father"]}, draft, *verses)["answer"] == draft


def test_the_named_speaker_can_supply_an_omitted_background_span(planned):
    ask, _ = planned
    plan = dict(subject="志明", target="子昂", event="", tasks=["age"], order="none")
    q = "小玲替人說話。志明和子昂兩兄弟，誰年長？"
    verses = ("小玲說：「求你把田給你哥哥志明。」", "子昂對她說：「他是我的哥哥。」")
    result = ask(q, plan, "無從判斷。", *verses)
    assert "志明比子昂年長" in result["answer"]
    assert ask(q.replace("小玲","明德"), plan, "待查。", *verses)["answer"] == "待查。"
    assert ask(q + "二人又是誰的孩子？", plan, "待查。", *verses)["answer"] == "待查。"


def test_marriage_role_takes_its_direction_from_the_person_asking(planned):
    ask, _ = planned
    line = "志明與國王明德結親，娶了明德的女兒為妻，接她進城。"
    plan = dict(subject="志明", target="明德", event="", tasks=["title"], order="none")
    q = "論這樁婚事，志明應該怎麼稱呼國王明德？"
    assert "明德是志明的岳父" in ask(q, plan, "結了親。", line)["answer"]
    reverse = plan | dict(subject="明德", target="志明")
    assert "志明是明德的女婿" in ask("從這婚事看，明德要叫志明什麼？", reverse, "待查。", line)["answer"]
    for bad in (line.replace("娶了","並未娶"), line.replace("明德的女兒","子昂的女兒"),
                line.replace("志明與","志明的兒子以琳與"), line.replace("國王","王后")):
        assert ask(q, plan, "未明。", bad)["answer"] == "未明。"


@pytest.mark.parametrize("q", [
    "以琳和志明是兄弟。子昂應該叫小玲什麼，為什麼呢？",
    "子昂應該叫小玲什麼，還要說明他們是透過誰有關係。",
    "子昂應該叫小玲什麼，請說出那個中間人的名字。",
    "子昂的哥哥應該叫小玲什麼？",
    "子昂當時多大，應該叫小玲什麼？",
])
def test_model_cannot_erase_an_added_condition_just_by_returning_title(planned, q):
    ask, _ = planned
    plan = dict(subject="子昂", target="小玲", event="", tasks=["title"], order="none")
    lines = ("子昂的父親是志明。", "小玲是志明的姊姊。")
    assert ask(q, plan, "未明。", *lines)["answer"] == "未明。"


def test_closed_scope_other_participant_cannot_be_filled_from_a_later_event(planned):
    ask, _ = planned
    q = "只看《創世記》一章一到二節，跟隨明德的兩個人，一個是小玲，另一個叫什麼名字？"
    plan = dict(subject="小玲", target="", event="跟隨明德", tasks=["other_member"], order="none")
    first = "跟從明德的那兩個人，一個是小玲。"
    next_line = "她先找着自己的妹妹以蘭。"
    draft = "另一位是以蘭。"
    result = ask(q, plan, draft, first, next_line)
    assert "沒有指明另一人" in result["answer"] and "以蘭" not in result["answer"]
    assert all(f"【創世記 1:{n}】" in result["answer"] for n in (1, 2))
    assert ask(q, plan, draft, first)["answer"] == draft
    assert ask(q, plan, draft, first, "她先找着自己的妹妹以蘭，同行的另一位就是以蘭。")["answer"] == draft
    assert ask(q, plan | {"event":"跟隨子昂"}, draft, first, next_line)["answer"] == draft


@pytest.mark.parametrize("proposal", [TimeoutError("offline"), {}, "text", None,
    {"subject":"子昂","target":"志明","event":"","tasks":["age"],"order":"none","answer":"fake"}])
def test_invalid_model_reply_falls_back_to_the_exact_draft(planned, proposal):
    ask, _ = planned
    body = ask("子昂和志明這對兄弟誰比較年輕？", proposal, "原答。", "志明是子昂的哥哥。")
    assert body["answer"] == "原答。"
    assert body["retrieval_stats"]["semantic_plan"]["status"] == "unavailable"


def test_default_retrieval_nonfamily_and_proved_cases_need_no_planner(planned):
    ask, seen = planned
    q = "子昂和志明這對兄弟誰比較年輕？"
    args = (q, None, "原答。", "志明是子昂的哥哥。")
    for opts in ({"use_semantic_plan":False}, {"retrieval_only":True}):
        result = ask(*args, **opts)
        assert result["retrieval_stats"]["semantic_plan"] is None
    out = ask("他們吃了什麼？", None, "餅。", "志明和子昂吃了餅。")
    assert out["answer"] == "餅。"
    proof = ask("小玲和志明，誰年長？", None, "不知道。", "小玲是志明的姊姊。")
    assert "小玲比志明年長" in proof["answer"] and not seen["reads"]


@pytest.mark.parametrize("draft", ["小玲是子昂的姑母。【創世記 1:1】【創世記 1:2】",
                                   "小玲是子昂的姑姑。【創世記 1:1】【創世記 1:2】"])
def test_synonymous_correct_title_is_kept_without_rewriting(planned, draft):
    ask, _ = planned
    q = "從爸爸這邊論親，子昂應該叫小玲什麼？"
    plan = dict(subject="子昂", target="小玲", event="", tasks=["title"], order="none")
    body = ask(q, plan, draft, "子昂的父親是志明。", "小玲是志明的姊姊。")
    assert body["answer"] == draft


@pytest.mark.parametrize("tasks,target", [
    (["father", "child"],"小玲"), (["father", "child"],""), (["title"],"小玲"),
])
def test_a_second_requested_family_member_cannot_be_silently_ignored(planned, tasks, target):
    ask, _ = planned
    q = "子昂的父親叫什麼，小玲又生了誰？"
    plan = dict(subject="子昂", target=target, tasks=tasks, order="none", event="")
    result = ask(q, plan, "待查。", "志明是子昂的父親。", "子昂的兒子是以琳。", "小玲生明德。")
    assert result["answer"] == "待查。"


@pytest.mark.parametrize("q,verse", [
    ("子昂和小玲在家族上有什麼關係？", "只有子昂，沒有其他記載。"),
    ("志明跟小玲什麼關係？又住在哪裡？", "小玲是志明的姊姊。"),
    ("小玲和志明這兩人誰年長？兩人相差幾歲？", "小玲是志明的姊姊。"),
])
def test_skip_model_when_a_required_name_or_verifier_is_missing(planned, q, verse):
    ask, seen = planned
    body = ask(q, {}, "原答。", verse)
    assert body["answer"] == "原答。"
    assert body["retrieval_stats"]["semantic_plan"]["called"] is False


def test_contradictory_direction_cannot_be_hidden_with_no_model_order(planned):
    ask, _ = planned
    plan = dict(subject="子昂", target="明德", event="", tasks=["distance"], order="none")
    q = "按這份名單，從子昂傳到明德，共有多少代呢？"
    assert ask(q, plan, "待查。", "明德生志明；志明生子昂。")["answer"] == "待查。"
