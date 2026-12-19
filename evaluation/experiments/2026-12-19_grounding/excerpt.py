"""A citation is a pointer to supplied text. The renderer, not the model, copies the verse."""
import re

_SYSTEM = """你是查考聖經的助手。用繁體中文精簡回答所有子問，只根據提供的經節和有據的輔助資料。
先自行辨別同名異人、父母、身分、地點和事件，不要複述問題。遇到是否同一人或地方，須先作明確判斷，再列出區別依據。
分清當事人所說、別人的命令和實際行動。算時間須依經文所載起訖，關係須從題目指定的那一方看另一方，不得以排列推斷長幼。
每行只答一個子問，結論要短而具體。不要加題目沒有問的背景、生平、講解或額外細節。
在每一行結論末尾逐節照抄直接證實該行的【書卷 章:節】標記，多節則並排例如【創世記 1:1】【創世記 1:2】。逐一照抄完整標記，程式會顯示原文及正式出處，不要憑空編造出處、抄經文或重述證據。
對照每個細節，確保引用的句子有說到，不能只引鄰近的話。例如身分和行動分列兩節時必須兩節都選。資料不足就說明缺哪一項證據，不得硬猜，不要替未能查得的事實選不相關的句子。
已可由原文判定、計算或連結的部分務必回答。"""
_TAG = re.compile(r'【([^【】\n]+? [0-9]+:[0-9]+(?:-[0-9]+)?)】([^\n]*)')
_INDEX = re.compile(r"【([^【】\n]+)】")


def prompt(user):
    context,split,question=user.rpartition("\n\n---\n\n")
    if not split:
        raise ValueError("Expected verse-labelled question")
    source=context.partition("\n\n以下是輔助資料（依經文整理）：")[0]
    verses={}
    for ref,text in _TAG.findall(source):
        if text.strip():
            verses.setdefault(ref, {})[text.strip()] = None
    return [{"role":"system","content":_SYSTEM}, {"role":"user","content":user}], verses


def render(text,verses):
    used={}
    def cite(m):
        ref=m[1].strip()
        if ref not in verses:
            return "〔引文未核實〕"
        used[ref]=verses[ref]
        return f"【{ref}】"
    answer=_INDEX.sub(cite,text).strip()
    if not used:
        return answer+"\n\n未能核實回答所用的經節，請對照原文。"
    return answer+"\n\n經文依據\n"+"\n".join(f"【{ref}】{part}" for ref,parts in used.items() for part in parts)
