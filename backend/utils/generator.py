"""
Answer generator using the configured LLM provider.
Constructs context prompt from retrieved passages and generates response.
"""

import json
import logging
import re

from config import settings
from utils.kg import kin_terms
from utils.llm import get_llm_client

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """你是一位聖經問答助手。你必須嚴格遵守以下規則：

規則：
1. 只能使用「提供的經文段落」中的資訊來回答，禁止使用經文以外的任何知識
2. 回答時必須引用具體的經文出處（書卷、章節）
3. 將相關經文內容整理成連貫的回答
4. 不要加入經文中沒有提到的推論、解讀或額外資訊
5. 回答使用繁體中文"""

CONTEXT_TEMPLATE = """以下是提供的經文段落（你只能使用這些內容來回答）：

{context}

---

嚴格根據以上經文段落的內容，回答以下問題。不要添加經文中沒有的資訊：
{question}"""

# With a chronology card (utils.regnal): experiment A's prompt (cards_common.py), byte for
# byte; the blind confirmation set measured exactly this. Rule 1 widened to the auxiliary
# block, which follows the passages, and the answer ends in one 「答案：」 line.
SYSTEM_PROMPT_AUX = """你是一位聖經問答助手。你必須嚴格遵守以下規則：

規則：
1. 只能使用「提供的經文段落」與「輔助資料」中的資訊來回答，禁止使用其他任何知識
2. 回答時必須引用具體的經文出處（書卷、章節）
3. 將相關經文內容整理成連貫的回答
4. 不要加入提供內容中沒有提到的推論、解讀或額外資訊
5. 回答使用繁體中文"""

AUX_LABEL = "以下是輔助資料（依經文整理）："
ANSWER_INSTRUCTION = "請先逐步列出推理，最後一行只寫「答案：」加上答案。"

CONTEXT_TEMPLATE_AUX = """以下是提供的經文段落（你只能使用這些內容來回答）：

{context}
{aux}
---

嚴格根據以上經文段落{aux_ref}的內容，回答以下問題。不要添加提供內容中沒有的資訊。{instruction}
{question}"""


_VERSE = re.compile(r"(?m)^\*\*(\d+(?:-\d+)?)\*\*[ \t]*")


def build_context_blocks(sources: list[dict], *, r3_evidence: bool = False) -> list[str]:
    """
    Build the blocks returned by include_context and shown to the model.
    The default format matches the legacy evaluation fallback. R3 evidence
    uses per-verse labels in place of block numbers.
    """
    blocks = []
    for i, src in enumerate(sources, 1):
        book = src.get("book_name", "")
        chapter = src.get("chapter_num", "")
        title = src.get("title", "")
        verse_range = src.get("verse_range", "")
        content = src.get("content", "")

        header = f"{book} 第{chapter}章"
        if r3_evidence and book and chapter:
            content = _VERSE.sub(lambda m: f"【{book} {chapter}:{m[1]}】", content)
        else:
            header = f"[{i}] {header}"
        if title:
            header += f" - {title}"
        if verse_range:
            header += f" ({verse_range}節)"

        blocks.append(f"{header}\n{content}")

    return blocks


def _build_context(sources: list[dict], *, r3_evidence: bool = False) -> str:
    """Build context string from retrieved sources."""
    return "\n\n".join(build_context_blocks(sources, r3_evidence=r3_evidence))


# the passages as the generator (and the chronology card's seed call) read them
build_context = _build_context


_KIN_QUESTION = re.compile(r"親屬|親戚|血緣|[父母][親系方]|祖父|祖母|幾代|家譜|[什甚]麼人|輩分|叔叔|伯父|"
                           r"哥哥|弟弟|姊姊|姐姐|妹妹|兄弟|姊妹|長幼|同母|同父|出生順序")
_R3_SYSTEM = """你是聖經問答助手。用繁體中文直接回答每個子問，只依據提供的經文和輔助資料。
先核對人物、地點和事件。名字相同時，比較父母、世代、官職、地點和年代。若有相互排斥的身分證據，明確說明差異。
可以串聯不同段落中明寫的事實。依經文中的先後順序敘述，分清命令、人物的說法和實際行動。
每個結論附上直接支持它的經文，照抄該句【】內的書卷和章節。不要把一段的出處套到另一段。資料不足時，說明缺少哪項證據。"""
_KIN_GUIDE = f"""
親屬題先確認題目所指的人。輔助資料若有同名警告，必須核對經文中的身分才能採用。
問「甲是乙的誰」時，從乙往甲看。先列出相連的親子，再核對稱謂。每跨一對親子算一代，中間人數扣除兩端。
直系往上查表，每列依序為親子代數、長輩稱謂和中間人數。
{kin_terms.generation_guide()}
由母親往上追溯母系時，按輩分使用外祖、外曾祖、外高祖。旁系先定位共同祖先，兄弟姊妹同輩，配偶不計入親子代數。
家譜的列名順序不能證明出生順序。判定長幼須有明確稱謂、年齡或出生記載，缺少時回答無法確定。
「某人的兒子」只表明兒子是男性。確認家長性別、同父或同母均須另有證據。兩位父親是兄弟時，兩人的兒子互為堂兄弟。
末行用「答案：」寫出所問方向的具體答案。"""


def build_messages(question: str, context: str, aux_block: str | None = None, *,
                   r3_evidence: bool = False) -> list[dict]:
    """Pair the context with its matching instructions, keeping the default prompts intact."""
    if r3_evidence:
        system = _R3_SYSTEM
        if _KIN_QUESTION.search(question) or aux_block:
            system += _KIN_GUIDE
        aux = f"\n\n{AUX_LABEL}\n{aux_block}" if aux_block else ""
        user = f"請根據下列經文回答問題。\n\n{context}{aux}\n\n---\n\n{question}"
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]
    if not aux_block:
        return [{"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": CONTEXT_TEMPLATE.format(context=context, question=question)}]
    user = CONTEXT_TEMPLATE_AUX.format(context=context, aux=f"\n{AUX_LABEL}\n{aux_block}\n",
                                       aux_ref="與輔助資料", instruction=ANSWER_INSTRUCTION,
                                       question=question)
    return [{"role": "system", "content": SYSTEM_PROMPT_AUX}, {"role": "user", "content": user}]


async def present_proof(question: str, sources: list[dict], proof: str) -> str:
    """Let the model arrange complete evidence lines. No generated prose enters the proof."""
    *facts, conclusion = proof.splitlines()
    n = len(facts)
    if n == 1:
        return f"{facts[0]}\n\n{conclusion}"
    schema = {"type": "object", "additionalProperties": False, "required": ["order"],
              "properties": {"order": {"type": "array", "minItems": n, "maxItems": n,
                                       "items": {"type": "integer", "minimum": 1, "maximum": n}}}}
    messages = build_messages(question, build_context(sources, r3_evidence=True), proof, r3_evidence=True)
    messages[0]["content"] = (f"輔助資料前 {n} 行是已核對的證據，按行從 1 編號到 {n}。"
                              "依題意安排證據的敘述順序，依序問世系時按世代排列。"
                              "order 只放行號，每個行號恰好一次，末行答案不用排。")
    try:
        raw = await get_llm_client().chat_json(messages=messages, schema=schema, max_tokens=96,
                                               thinking=False, timeout=12.0)
        order = json.loads(raw)["order"]
        if (isinstance(order, list) and all(type(i) is int for i in order)
                and sorted(order) == list(range(1, n + 1))):
            facts = [facts[i - 1] for i in order]
    except (NotImplementedError, TimeoutError):
        pass
    except Exception as exc:
        logger.warning("Keeping the verified order of kinship evidence: %r", exc)
    return "\n".join([*facts, "", conclusion])


async def generate_answer(question: str, sources: list[dict], aux_block: str | None = None, *,
                          r3_evidence: bool = False) -> str:
    """
    Generate an answer using the configured LLM provider.

    Args:
        question: User's question.
        sources: Top-k retrieved and reranked passages.
        aux_block: A chronology card (utils.regnal) to answer with, or None.

    Returns:
        Generated answer text.
    """
    if not sources:
        return "找不到相關的經文內容來回答這個問題。"

    try:
        llm = get_llm_client()
        messages = build_messages(question, _build_context(sources, r3_evidence=r3_evidence), aux_block,
                                  r3_evidence=r3_evidence)
        answer = await llm.chat(
            messages=messages,
            temperature=settings.llm_temperature,
            max_tokens=settings.llm_max_tokens,
        )
        return answer or "生成回答時發生錯誤。"

    except Exception as e:
        logger.error(f"LLM generation failed: {e}")
        return f"生成回答時發生錯誤：{e}"
