"""Test direction, completeness and the final citations through POST /query."""
import pytest

from test_answer_verify import http, served, verify_query


@pytest.fixture
def bidirectional(verify_query):
    ask, seen = verify_query

    def query(question, *verses, draft="無法判斷。", **flags):
        return ask(question, draft, *verses, **({"use_answer_verify": False, "use_bidirectional_kin": True} | flags))

    return query, seen


def test_the_same_family_fact_supports_both_perspectives_with_independent_sex_evidence(bidirectional):
    ask, seen = bidirectional
    verses = ("明德的兒子是志明。", "志明的女兒是以琳。")
    forward = ask("志明該怎麼稱呼以琳？", *verses)
    assert forward["answer"] == "以琳是志明的女兒。【創世記 1:2】"
    reverse = ask("志明是以琳的什麼人？", *verses)
    assert reverse["answer"] == "志明是以琳的父親。【創世記 1:1】【創世記 1:2】"
    assert not seen["reads"]


@pytest.mark.parametrize("question, expected", [
    ("《創世記》第一章裡，子昂是明德的誰？", "子昂是明德的曾孫"),
    ("按《創世記》第一章，子昂該怎麼稱呼明德？", "明德是子昂的曾祖父"),
])
def test_three_generations_through_nonfirst_child_in_a_list(bidirectional, question, expected):
    ask, _ = bidirectional
    result = ask(question, "明德是志明的父親。志明是明德的兒子。", "志明的兒子是以蘭、小玲。", "小玲的兒子是子昂。")
    assert result["answer"] == expected + "。【創世記 1:1】【創世記 1:2】【創世記 1:3】"


@pytest.mark.parametrize("question, claim", [
    ("子昂該如何稱呼以蘭？", "以蘭是子昂的祖母"),
    ("小玲是志明的甚麼人？", "小玲是志明的外孫女"),
    ("志明是小玲的什麼人？", "志明是小玲的外祖父"),
])
def test_maternal_and_paternal_lines_do_not_swap(bidirectional, question, claim):
    ask, _ = bidirectional
    text = ("明德從以蘭氏生志明；志明從以琳氏生子昂。" if "子昂" in question else
            "明德的兒子是志明。志明的女兒是以琳。以琳的女兒是小玲。")
    result = ask(question, text)
    assert result["answer"].startswith(claim + "。")


@pytest.mark.parametrize("question, claim", [
    ("從以蘭的角度來說，志明是她的誰？", "志明是以蘭的哥哥"),
    ("以蘭是志明的誰？", "以蘭是志明的妹妹"),
    ("照《創世記》第一章的家譜，子昂要怎麼稱呼以蘭？", "以蘭是子昂的姑姑"),
    ("子昂是以蘭的什麼人？", "子昂是以蘭的姪子"),
    ("從小玲的角度來看，該怎麼稱呼志明？", "志明是小玲的舅舅"),
    ("小玲是志明的誰？", "小玲是志明的外甥女"),
])
def test_a_siblings_family_can_be_traversed_from_either_end(bidirectional, question, claim):
    ask, _ = bidirectional
    result = ask(question, "明德的兒子是志明。志明的妹子是以蘭。", "志明的兒子是子昂；以蘭的女兒是小玲。")
    assert result["answer"].startswith(claim + "。")
    assert "【創世記 1:1】" in result["answer"]
    if "子昂" in question or "小玲" in question:
        assert "【創世記 1:2】" in result["answer"]


@pytest.mark.parametrize("question, claim", [
    ("志明要怎麼稱呼以琳？", "以琳是志明的妻子"),
    ("以琳的角度來看，該怎麼稱呼志明？", "志明是以琳的丈夫"),
    ("志明成了子昂的什麼人？", "志明是子昂的妹夫"),
    ("子昂是志明的誰？", "子昂是志明的妻兄"),
    ("以琳是明德的什麼人？", "以琳是明德的媳婦"),
    ("志明是小玲的什麼人？", "志明是小玲的女婿"),
])
def test_spouse_and_a_spouses_family_have_inverse_relations(bidirectional, question, claim):
    ask, _ = bidirectional
    result = ask(question, "明德的兒子是志明。志明娶了以琳為妻。", "小玲的兒子是子昂。子昂的妹子是以琳。小玲的女兒是以琳。")
    assert result["answer"].startswith(claim + "。")


@pytest.mark.parametrize("question, verses", [
    ("志明是子昂的什麼人？", ["志明的兒子是子昂。"]),
    ("志明是子昂的什麼人？", ["明德的兒子是志明。志明的兒子是子昂。", "子昂的父親是以琳。"]),
    ("志明是子昂的什麼人？", ["明德的兒子是志明。志明的兒子是子昂。", "志明不是子昂的父親。"]),
    ("志明是子昂的什麼人？", ["志明的兒子是子昂。子昂的兒子是志明。"]),
    ("志明是子昂的什麼人？", ["志明是子昂的父親。志明是子昂的母親。"]),
    ("志明是子昂的什麼人？", ["明德的兒子是志明。以琳的兒子是志明。志明的兒子是子昂。以琳是小玲的父親。明德是以蘭的父親。"]),
    ("只看《創世記》第一章第二節，志明是子昂的誰？", ["小玲的兒子是志明。", "志明的兒子是子昂。"]),
    ("小玲去了哪裡？志明是子昂的誰？", ["明德的兒子是志明。志明的兒子是子昂。"]),
    ("幾代之後，志明是子昂的誰？", ["明德的兒子是志明。志明的兒子是子昂。"]),
    ("他們的父親志明是子昂的誰？", ["明德的兒子是志明。志明的兒子是子昂。"]),
])
def test_do_not_guess_with_missing_sex_evidence_competing_identities_or_extra_tasks(bidirectional, question, verses):
    ask, _ = bidirectional
    assert ask(question, *verses, draft="保留完整原答。")["answer"] == "保留完整原答。"


@pytest.mark.parametrize("question", [
    "依《創世記》第一章的家譜，小玲該怎麼稱呼以蘭氏？",
    "《創世記》第一章列出以琳的家譜。從小玲這邊看，以蘭氏是她的誰？",
    "照《創世記》一章所說，以蘭氏是小玲的什麼人？",
    "若從小玲的角度來看，應該叫以蘭氏什麼？",
])
def test_surname_suffix_and_background_do_not_change_the_pair(bidirectional, question):
    ask, _ = bidirectional
    result = ask(question, "明德從以蘭氏生志明；志明從以琳氏生小玲。")
    assert "以蘭氏是小玲的祖母。【創世記 1:1】" == result["answer"]


def test_sufficient_direct_answer_already_has_the_proof(bidirectional):
    ask, _ = bidirectional
    draft = "按原文，志明是子昂的父親。【創世記 1:1】"
    result = ask("志明是子昂的誰？", "志明是子昂的父親。", draft=draft)
    assert result["answer"] == draft
    assert result["retrieval_stats"]["bidirectional_kin"]["status"] == "kept"


@pytest.mark.parametrize("question, text, claim", [
    ("按家譜，子昂是以蘭的誰？", "小玲生了子昂；他是牧羊人。子昂的妹子是以蘭。", "子昂是以蘭的哥哥"),
    ("以蘭要怎麼稱呼志明？", "志明的妻名叫以蘭。", "志明是以蘭的丈夫"),
    ("小玲是志明的什麼人？", "志明是小玲的丈夫。", "小玲是志明的妻子"),
    ("被召的以蘭太后該怎麼稱呼子昂這位親人？", "子昂王召了他祖母以蘭太后進宮。", "子昂是以蘭的孫子"),
    ("以蘭是子昂的誰？", "子昂王召了他祖母以蘭太后進宮。", "以蘭是子昂的祖母"),
    ("從子昂這邊看，以蘭是他的誰？", "以蘭是子昂的姊姊。", "以蘭是子昂的姊姊"),
])
def test_explicit_titles_and_a_single_local_antecedent(bidirectional, question, text, claim):
    ask, _ = bidirectional
    assert ask(question, text)["answer"] == claim + "。【創世記 1:1】"


def test_sibling_label_does_not_establish_an_unnamed_speakers_sex(bidirectional):
    ask, _ = bidirectional
    result = ask("子昂是以蘭的誰？", "小玲生了子昂和志明；他是牧羊人。子昂的妹子是以蘭。")
    assert result["answer"] == "無法判斷。"


@pytest.mark.parametrize("draft", [
    "按記載，志明是子昂的父親。（創世記 第1章 1節）",
    "從子昂的角度，志明是他的父親。【創世記 1:1】",
])
def test_equivalent_cited_answer_is_left_alone(bidirectional, draft):
    ask, _ = bidirectional
    result = ask("志明是子昂的誰？", "志明是子昂的父親。", draft=draft)
    assert result["answer"] == draft


def test_adjacent_marriage_account_requires_both_the_actor_and_the_brides_family(bidirectional):
    ask, _ = bidirectional
    verses = ("志明就曉得他父親明德不喜歡那地的女子，",
              "便往小玲那裏去，在他二妻之外又娶了以蘭為妻。她是以琳的女兒，子昂的妹子。")
    answer = ask("子昂該怎麼稱呼志明這位姻親？", *verses)["answer"]
    assert answer == "志明是子昂的妹夫。【創世記 1:1】【創世記 1:2】"
    result = ask("志明是子昂的誰？", "志明和以琳去見明德，", verses[1])
    assert result["answer"] == "無法判斷。"


@pytest.mark.parametrize("question, expected", [
    ("照經文，對子昂來說，志明是什麼人？", "志明是子昂的父親"),
    ("從志明的角度看，子昂算他的什麼人？", "子昂是志明的兒子"),
    ("子昂應該怎樣稱呼志明？", "志明是子昂的父親"),
    ("志明該叫子昂什麼？", "子昂是志明的兒子"),
    ("志明是子昂的哪一位親屬？", "志明是子昂的父親"),
])
def test_genealogy_with_name_and_title_in_apposition(bidirectional, question, expected):
    ask, _ = bidirectional
    result = ask(question, "明德的兒子志明回來。", "志明的兒子子昂進了城。")
    assert expected in result["answer"]


def test_wrong_verse_number_with_the_same_prefix_is_not_a_match(bidirectional):
    ask, _ = bidirectional
    result = ask("志明是子昂的誰？", "志明是子昂的父親。", draft="志明是子昂的父親。【創世記 1:11】")
    assert result["answer"] == "志明是子昂的父親。【創世記 1:1】"


def test_feature_is_off_by_default_and_does_not_intercept_retrieval_only(verify_query):
    ask, seen = verify_query
    q = "志明是子昂的什麼人？"
    result = ask(q, "保留原答。", "志明是子昂的父親。", use_answer_verify=False)
    assert result["answer"] == "保留原答。" and not result["retrieval_stats"].get("bidirectional_kin")
    result = ask(q, "保留原答。", "志明是子昂的父親。", use_bidirectional_kin=True, retrieval_only=True)
    assert not result["answer"] and not result["retrieval_stats"].get("bidirectional_kin")
    assert not seen["reads"]


@pytest.mark.parametrize("question, text", [
    ("志明是子昂的什麼人？", "明德的兒子是志明。若志明的兒子是子昂，必不如此。"),
    ("在家中誰比較年長，志明是子昂的什麼人？", "明德的兒子是志明。志明的兒子是子昂。"),
    ("要查明幾件事。志明是子昂的誰？", "明德的兒子是志明。志明的兒子是子昂。"),
    ("若以蘭成了子昂的妻子，志明是子昂的誰？", "明德的兒子是志明。志明的兒子是子昂。"),
    ("志明該怎麼稱呼子昂？", "志明的弟弟是子昂。子昂的弟弟是志明。"),
    ("請問志明該怎麼稱呼子昂？", "志明的父親是子昂。子昂的兒子是以蘭。以蘭的兒子是志明。"),
])
def test_abstain_on_unanswered_conditions_or_inconsistent_edges(bidirectional, question, text):
    ask, _ = bidirectional
    result = ask(question, text)
    assert result["answer"] == "無法判斷。"
