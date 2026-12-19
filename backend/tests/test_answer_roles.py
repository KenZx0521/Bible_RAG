"""Role binding and evidence checks through /api/v1/query."""
import pytest

from test_answer_verify import verify_query, http, served


@pytest.fixture
def roles(verify_query):
    query, seen = verify_query

    def ask(*args, **kwargs):
        return query(*args, **({"use_answer_roles": True, "use_answer_verify": False} | kwargs))

    return ask, seen


def test_event_object_is_not_a_genealogy_endpoint(roles):
    ask, seen = roles
    result = ask("起來攻擊以琳的子昂，往上數幾代才到明德？從子昂的父親開始，中間依次是誰？",
                 "志明是明德的孫子。", "明德的曾孫、志明的孫子、小玲的兒子子昂，與眾人進城。")
    assert "相隔三代" in result["answer"] and "中間依序為小玲、志明。" in result["answer"]
    assert "【創世記 1:1】" in result["answer"]
    trace = result["retrieval_stats"]["answer_roles"]
    assert trace["subject"] == "子昂" and trace["target"] == "明德"
    assert trace["background"] == ["以琳"]
    assert len(seen["chats"]) == 1 and not seen["reads"]


def test_action_and_child_are_distinct_from_the_mothers_brother(roles):
    ask, _ = roles
    verse = "子昂娶了明德的女兒，志明的妹妹，小玲為妻，她給他生了以琳、以蘭。"
    q = "以蘭該怎麼稱呼志明？"
    draft = "志明是以蘭母親的兄弟。"
    other = "明德的兒子志明。"
    assert ask(q, draft, verse)["answer"] == draft
    assert ask("只看創世記一章一節，" + q, draft, verse, other)["answer"] == draft
    result = ask(q, draft, verse, other)
    assert "志明是以蘭的舅舅" in result["answer"] and all(x in result["answer"] for x in ("【創世記 1:1】", "【創世記 1:2】"))
    assert result["retrieval_stats"]["answer_roles"]["parts"][0]["subject"] == "以蘭"
    inverse = ask("志明該怎麼稱呼以蘭？", "經文不足。", verse, other)
    assert inverse["answer"] == "經文不足。"


def test_fathers_sister_requires_evidence_identifying_the_father(roles):
    ask, _ = roles
    q = "子昂若按父親這邊的親屬關係來稱呼小玲，該叫她什麼？"
    line = "小玲將志明的兒子子昂藏起來。小玲是明德的女兒，志明的妹子，以琳的妻。"
    draft = "小玲是子昂的姑或姨。"
    assert ask(q, draft, line)["answer"] == draft
    out = ask(q, draft, "志明的母親見她兒子死了。", line)
    assert "小玲是子昂的姑姑" in out["answer"]
    assert "【創世記 1:1】" in out["answer"] and "【創世記 1:2】" in out["answer"]
    assert "或姨" not in out["answer"]


@pytest.mark.parametrize("suffix", ["誰的年紀比較大", "哪一位年紀較大", "誰比較年輕"])
def test_age_evidence_preserves_the_subject_across_adjacent_verses(roles, suffix):
    ask, _ = roles
    q = "子昂和志明兩兄弟，" + suffix + "？"
    first, second = "有人前來，一個是志明的兄弟子昂。", "他先找着自己的哥哥志明，對他說話。"
    draft = "不知道他們的歲數。"
    result = ask(q, draft, first, second)
    assert "志明比子昂年長" in result["answer"] and "子昂比志明年輕" in result["answer"]
    assert "【創世記 1:1】" in result["answer"] and "【創世記 1:2】" in result["answer"]
    for bad in [("子昂和志明是兄弟。", second), (first, "後來以琳進城。", second),
                (first, "他遇見自己的哥哥明德。"), (first, second, "志明是子昂的弟弟。")]:
        assert ask(q, draft, *bad)["answer"] == draft


def test_resolve_the_interlocutor_relationship_and_reply_as_distinct_requests(roles):
    ask, _ = roles
    q = "子昂宴席上，跳舞的女子出去向誰請教該求什麼？那人跟她是什麼關係，給了她什麼主意？"
    draft = "她的母親叫她求糧食。"
    lines = ("子昂娶了志明的妻子小玲。子昂擺設筵席。", "小玲的女兒進來跳舞，大家很歡喜。",
             "她出去對她母親說：「我可以求什麼呢？」她母親說：「糧食。」")
    result = ask(q, draft, *lines)
    assert all(s in result["answer"] for s in ("小玲", "母親", "糧食", "【創世記 1:2】", "【創世記 1:3】"))
    assert [p["kind"] for p in result["retrieval_stats"]["answer_roles"]["parts"]] == [
        "identity", "relation", "reply"]
    for bad in [lines[1:], lines[:2], (lines[0], lines[1], "以蘭的女兒進來跳舞。", lines[2])]:
        assert ask(q, draft, *bad)["answer"] == draft
    assert ask(q + "然後去了哪裏？", draft, *lines)["answer"] == draft


def test_an_unidentified_member_is_not_a_person_encountered_afterwards(roles):
    ask, _ = roles
    q = "只讀《創世記》一章一至三節，除了子昂，另一位跟從明德的人叫什麼？"
    first = "跟從明德的那兩個人，一個是志明的兄弟子昂。"
    next_line = "他先找着自己的哥哥志明，對他說：「找到了。」"
    last = "於是領他去見明德。"
    draft = "另一位是志明。"
    out = ask(q, draft, first, next_line, last)
    assert "沒有指明另一人" in out["answer"] and "另一位是志明" not in out["answer"]
    assert all(f"【創世記 1:{n}】" in out["answer"] for n in (1, 2, 3))
    for lines in [(first, next_line), (first, next_line, "另一位是以琳。"),
                  (first, "以琳也跟從明德。", last), (first, next_line, "二人正是子昂與志明。")]:
        assert ask(q, draft, *lines)["answer"] == draft
    assert ask(q.split("，", 1)[1], draft, first, next_line, last)["answer"] == draft


@pytest.mark.parametrize("q", [
    "子昂該如何稱呼明德？是透過哪一位家人有這層關係的？",
    "明德是子昂的哪一位親人？中間那一代是誰？",
    "子昂怎麼稱呼明德，透過誰有這層關係？",
])
def test_two_directional_edges_answer_both_the_title_and_the_intermediate(roles, q):
    ask, _ = roles
    lines = ("子昂的母親是小玲。", "小玲是明德的女兒。", "明德是志明的兒子。")
    body = ask(q, "明德是子昂的祖父。", *lines)
    assert "明德是子昂的外祖父" in body["answer"] and "母親小玲" in body["answer"]
    assert all(f"【創世記 1:{n}】" in body["answer"] for n in (1, 2, 3))
    assert ask(q, "不確定。", *lines[:2])["answer"] == "不確定。"
    assert ask(q, "不確定。", *lines, "明德是以琳的女兒。")["answer"] == "不確定。"
    assert ask(q + "他在何處出生？", "不確定。", *lines)["answer"] == "不確定。"


def test_event_wording_may_add_a_sequence_marker_but_must_match_the_event(roles):
    ask, _ = roles
    q = "只讀創世記一章一至二節，除了子昂，另一個聽見以蘭的話就跟從明德的人是誰？"
    first = "聽見以蘭的話跟從明德的那兩個人，一位是子昂。"
    after = "他先找着自己的哥哥志明。"
    assert "沒有指明另一人" in ask(q, "另一個是志明。", first, after)["answer"]
    assert ask(q.replace("明德", "以琳"), "不知道。", first, after)["answer"] == "不知道。"


def test_each_parent_request_is_bound_to_its_own_person(roles):
    ask, _ = roles
    q = "子昂和小玲各自的父親叫什麼？"
    lines = ("子昂的父親是志明。", "小玲的父親是明德。")
    draft = "兩人的父親都是明德。"
    body = ask(q, draft, *lines)
    assert "子昂的父親是志明。【創世記 1:1】" in body["answer"]
    assert "小玲的父親是明德。【創世記 1:2】" in body["answer"]
    assert [p["subject"] for p in body["retrieval_stats"]["answer_roles"]["parts"]] == ["子昂", "小玲"]
    missing = ask(q, draft, lines[0])
    assert missing["answer"] == draft
    assert [p["state"] for p in missing["retrieval_stats"]["answer_roles"]["parts"]] == ["missing", "unresolved"]
    assert ask(q + "最近的共同祖先是誰？", draft, *lines)["answer"] == draft
    assert ask(q, draft, *lines, "小玲的父親是以蘭。")["answer"] == draft


def test_two_parent_roles_can_point_to_the_same_child_but_not_the_same_parent(roles):
    ask, _ = roles
    q = "子昂的母親和父親分別是誰？"
    lines = ("小玲是子昂的母親。", "志明是子昂的父親。")
    body = ask(q, "子昂的父親是小玲。", *lines)
    assert "子昂的母親是小玲。【創世記 1:1】" in body["answer"]
    assert "子昂的父親是志明。【創世記 1:2】" in body["answer"]
    for bad in [(lines[0], "小玲是子昂的父親。"), (lines[0], "子昂是志明的父親。"),
                (lines[0], lines[1], "志明不是子昂的父親。")]:
        assert ask(q, "不詳。", *bad)["answer"] == "不詳。"


@pytest.mark.parametrize("q", [
    "子昂和志明的力氣誰比較大？",
    "子昂和志明在哪裏出生，誰比較年輕？",
    "子昂和志明相差幾歲，誰的年紀較大？",
    "子昂和志明兩兄弟，誰年紀較大，還做了什麼？",
])
def test_age_order_cannot_replace_another_answer(roles, q):
    ask, _ = roles
    assert ask(q, "答覆待查。", "志明是子昂的哥哥。")["answer"] == "答覆待查。"


def test_no_kin_rewrite_for_extra_question_negation_or_a_different_subject(roles):
    ask, _ = roles
    q = "曾去找以琳的子昂，往上數幾代才到明德？"
    line = "明德的曾孫、志明的孫子、小玲的兒子子昂。"
    for suffix in ("從志明開始，中間有哪些人？", "中間有哪些人，最後去了哪裏？",
                   "還有誰是他的兄弟？", "中間的兩人誰是哥哥？"):
        assert ask(q + suffix, "待查。", line)["answer"] == "待查。"
    for q2 in ("他在哪裡，" + q, "並非" + q):
        assert ask(q2, "待查。", line)["answer"] == "待查。"


def test_role_opt_in_cannot_override_proofs_and_does_not_affect_retrieval(roles):
    ask, _ = roles
    q = "子昂和志明，誰比較年輕？"
    for flags in ({"use_answer_roles": False}, {"retrieval_only": True}):
        out = ask(q, "未明。", "子昂的哥哥志明。", **flags)
        assert out["answer"] == ("" if flags.get("retrieval_only") else "未明。")
        assert out["retrieval_stats"]["answer_roles"] is None
    proved = ask("志明和小玲誰年長？", "不清楚。", "小玲是志明的姊姊。")
    assert "小玲比志明年長" in proved["answer"]
    assert proved["retrieval_stats"]["answer_roles"] is None


@pytest.mark.parametrize("parent,rank,title", [
    ("母親", "哥哥", "舅舅"), ("母親", "妹妹", "阿姨"),
    ("父親", "姊姊", "姑姑"), ("父親", "哥哥", "伯父"), ("父親", "弟弟", "叔父"),
])
def test_compose_parent_and_rank_within_the_same_family(roles, parent, rank, title):
    ask, _ = roles
    q = "子昂該怎麼稱呼志明？"
    lines = (f"子昂的{parent}是小玲。", f"志明是小玲的{rank}。")
    out = ask(q, "無法判斷。", *lines)
    assert f"志明是子昂的{title}" in out["answer"]
    assert "【創世記 1:1】" in out["answer"] and "【創世記 1:2】" in out["answer"]
    assert ask(q, "待查。", *lines, f"志明不是小玲的{rank}。")["answer"] == "待查。"
    assert ask(q, "待查。", *lines, f"子昂的{parent}是以蘭。")["answer"] == "待查。"
    assert ask(q, "待查。", lines[0], "志明是明德的哥哥。")["answer"] == "待查。"


@pytest.mark.parametrize("q", [
    "他在哪裡，子昂該怎麼稱呼志明？",
    "子昂若按父親這邊的親屬關係來稱呼志明，該叫她什麼？",
    "子昂的母親是誰，子昂該怎麼稱呼志明？",
])
def test_preserve_unanswered_prefix_and_required_lineage(roles, q):
    ask, _ = roles
    body = ask(q, "不確定。", "子昂的母親是小玲。", "志明是小玲的妹妹。")
    assert body["answer"] == "不確定。"


def test_an_event_cannot_supply_the_roles_for_a_different_host(roles):
    ask, _ = roles
    q = "明德宴席上，跳舞的女子出去向誰請教該求什麼？那人跟她是什麼關係，給了她什麼主意？"
    lines = ("子昂娶了志明的妻子小玲。子昂擺設筵席。", "小玲的女兒進來跳舞，大家很歡喜。",
             "她出去對她母親說：「我可以求什麼呢？」她母親說：「糧食。」")
    assert ask(q, "待查。", *lines)["answer"] == "待查。"
    assert ask(q, "待查。", "明德擺設筵席。", *lines)["answer"] == "待查。"
    assert ask(q.replace("明德宴席", "子昂生日宴"), "待查。", *lines)["answer"] == "待查。"
