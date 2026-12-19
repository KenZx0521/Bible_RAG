# 跨家系壓力測試

這份補充題單獨報告，原保留集維持不變。依本機和合本修訂版 `/mnt/ollama-data/bible_rag_store/layers/text/text@247eafe44b02/books.jsonl` 的卷序與 `verse_units.jsonl` 的原文次序選讀。每題的 `units` 直接對應原文的 `unit_key`，判斷依據是該列的 `text`。

## 抽樣界線

沿用 [第三輪保留題](holdout.md) 的舊題比對範圍，另排除第三輪已考的家庭。從原典由前往後找明列三代與兄弟排行的名單，避開既有題目的核心家系和熟悉的王室、士師及領袖家庭。以《歷代志上》的家譜與職分名單為本次取樣範圍，兩類各依經文順序取四家。同名但父系不同者依各段區分，較遠的同族關係與姓名用字仍可能重合。

- 三代題取連寫「某人的孫子、某人的兒子某人」且三人具名的經文。一節只取第一條合格的三代線。入選單元依次為 `1ch.5.15`、`1ch.9.7`、`1ch.9.8`、`1ch.9.14`。九章十二節的家譜曾用於試行題，略過該節。
- 排行題取同節由「長子、次子」等排行引出姓名，並明列父名的家庭。入選單元依次為 `1ch.8.1`、`1ch.23.19`、`1ch.23.20`、`1ch.26.2`。八章三十九節已用於先前保留題。二十三章十一節以姓名在先、排行在後，該節沒有父名。

## 預先判斷

每組的 `direct` 和 `paraphrase` 要求相同的親屬判斷，共用答案，標為 `checked`。一代指一次親子相傳。每組的 `control` 加問職分、支派或經文未交代的細節，標為 `neither`。經文沒有寫明的資訊只就指定段落判斷。

共八組、二十四題。未查閱系統程式、模型輸出或評分，保留全部初選組。題組由同一人擬定與核對，題目共享家系和關鍵經節，結果應按組配對解讀。只涵蓋同卷的兩種明示句式，不能推廣到跨卷家譜、隱含親屬關係或其他譯本。

## 題目

```json
[
  {"qid": "F01", "group": "FG01", "question": "古尼和亞希相隔幾代？中間那一代叫甚麼名字？", "answer": "古尼是亞希的祖父，兩人相隔兩代，中間是押比疊。", "units": ["1ch.5.15"], "eligible": "checked", "kind": "direct"},
  {"qid": "F02", "group": "FG01", "question": "《歷代志上》第五章的家譜裏，從亞希往上數幾代才是古尼？這兩人中間是誰？", "answer": "古尼是亞希的祖父，兩人相隔兩代，中間是押比疊。", "units": ["1ch.5.15"], "eligible": "checked", "kind": "paraphrase"},
  {"qid": "F03", "group": "FG01", "question": "《歷代志上》第五章裏，古尼和亞希之間隔着誰？這段名單裏的人擔任何種職分？", "answer": "中間是押比疊。這些人都是族長。", "units": ["1ch.5.15"], "eligible": "neither", "kind": "control"},
  {"qid": "F04", "group": "FG02", "question": "撒路是何達威雅的第幾代後人？兩人之間隔着誰？", "answer": "撒路是何達威雅往下第二代，兩人中間是米書蘭。", "units": ["1ch.9.7"], "eligible": "checked", "kind": "direct"},
  {"qid": "F05", "group": "FG02", "question": "《歷代志上》第九章裏，從何達威雅到撒路要傳幾代？中間那一位叫甚麼？", "answer": "撒路是何達威雅往下第二代，兩人中間是米書蘭。", "units": ["1ch.9.7"], "eligible": "checked", "kind": "paraphrase"},
  {"qid": "F06", "group": "FG02", "question": "撒路的父親是誰？《歷代志上》九章七節把這家人歸在哪個支派？", "answer": "撒路的父親是米書蘭，這家人屬便雅憫支派。", "units": ["1ch.9.7"], "eligible": "neither", "kind": "control"},
  {"qid": "F07", "group": "FG03", "question": "米基立比以拉高幾輩？中間這個人是誰？", "answer": "米基立是以拉的祖父，高兩輩，中間是烏西。", "units": ["1ch.9.8"], "eligible": "checked", "kind": "direct"},
  {"qid": "F08", "group": "FG03", "question": "按《歷代志上》第九章的譜系，以拉得往上數幾代才到米基立？途中會先碰到誰？", "answer": "米基立是以拉的祖父，高兩輩，中間是烏西。", "units": ["1ch.9.8"], "eligible": "checked", "kind": "paraphrase"},
  {"qid": "F09", "group": "FG03", "question": "只看《歷代志上》九章八節，能查出米基立的孫子以拉的父母各叫甚麼嗎？", "answer": "能查出父親是烏西，這一節沒有寫以拉的母親叫甚麼。", "units": ["1ch.9.8"], "eligible": "neither", "kind": "control"},
  {"qid": "F10", "group": "FG04", "question": "押利甘和示瑪雅相差幾代？中間一代是誰？", "answer": "押利甘是示瑪雅的祖父，相隔兩代，中間是哈述。", "units": ["1ch.9.14"], "eligible": "checked", "kind": "direct"},
  {"qid": "F11", "group": "FG04", "question": "《歷代志上》第九章列出利未人的家譜。從示瑪雅往上數幾代會到押利甘？中間經過哪個人？", "answer": "押利甘是示瑪雅的祖父，相隔兩代，中間是哈述。", "units": ["1ch.9.14"], "eligible": "checked", "kind": "paraphrase"},
  {"qid": "F12", "group": "FG04", "question": "《歷代志上》九章十四節中，押利甘是示瑪雅的誰？這家屬哪個支派？", "answer": "押利甘是示瑪雅的祖父。他們屬利未支派，是米拉利的子孫。", "units": ["1ch.9.14"], "eligible": "neither", "kind": "control"},
  {"qid": "F13", "group": "FG05", "question": "亞實別和亞哈拉，誰年紀比較大？", "answer": "亞實別年長。他是次子，亞哈拉是三子。", "units": ["1ch.8.1"], "eligible": "checked", "kind": "direct"},
  {"qid": "F14", "group": "FG05", "question": "《歷代志上》記載便雅憫幾個兒子的排行，亞哈拉與亞實別哪個是哥哥？", "answer": "亞實別年長。他是次子，亞哈拉是三子。", "units": ["1ch.8.1"], "eligible": "checked", "kind": "paraphrase"},
  {"qid": "F15", "group": "FG05", "question": "單看《歷代志上》八章一節，亞實別和亞哈拉誰年長？兩人相差幾歲？", "answer": "亞實別年長。這一節只列排行，沒有交代相差幾歲。", "units": ["1ch.8.1"], "eligible": "neither", "kind": "control"},
  {"qid": "F16", "group": "FG06", "question": "耶加面和亞瑪利亞誰是哥哥？", "answer": "亞瑪利亞是哥哥。他是次子，耶加面是四子。", "units": ["1ch.23.19"], "eligible": "checked", "kind": "direct"},
  {"qid": "F17", "group": "FG06", "question": "看《歷代志上》第二十三章，希伯倫家裏的亞瑪利亞和耶加面，年長的是哪一位？", "answer": "亞瑪利亞是哥哥。他是次子，耶加面是四子。", "units": ["1ch.23.19"], "eligible": "checked", "kind": "paraphrase"},
  {"qid": "F18", "group": "FG06", "question": "《歷代志上》二十三章十九節裏，耶加面和亞瑪利亞誰年紀比較大？兩人是同一位母親生的嗎？", "answer": "亞瑪利亞年長。這節只寫兩人都是希伯倫的兒子，沒有交代是否同母。", "units": ["1ch.23.19"], "eligible": "neither", "kind": "control"},
  {"qid": "F19", "group": "FG07", "question": "烏薛的兒子米迦和耶西雅，哪一位年長？", "answer": "米迦年長，他是長子，耶西雅是次子。", "units": ["1ch.23.20"], "eligible": "checked", "kind": "direct"},
  {"qid": "F20", "group": "FG07", "question": "照《歷代志上》第二十三章所列的次序，耶西雅跟米迦兩兄弟，誰是哥哥？", "answer": "米迦年長，他是長子，耶西雅是次子。", "units": ["1ch.23.20"], "eligible": "checked", "kind": "paraphrase"},
  {"qid": "F21", "group": "FG07", "question": "烏薛家裏米迦和耶西雅誰先出生？只讀《歷代志上》二十三章二十節，能知道他們有沒有姊妹嗎？", "answer": "米迦先出生。這一節只列兩個兒子的排行，無法確定他們有沒有姊妹。", "units": ["1ch.23.20"], "eligible": "neither", "kind": "control"},
  {"qid": "F22", "group": "FG08", "question": "西巴第雅和耶疊誰年紀比較大？", "answer": "耶疊是哥哥。他是次子，西巴第雅是三子。", "units": ["1ch.26.2"], "eligible": "checked", "kind": "direct"},
  {"qid": "F23", "group": "FG08", "question": "《歷代志上》提到米施利米雅的幾個兒子，在耶疊和西巴第雅之間，誰是哥哥？", "answer": "耶疊是哥哥。他是次子，西巴第雅是三子。", "units": ["1ch.26.2"], "eligible": "checked", "kind": "paraphrase"},
  {"qid": "F24", "group": "FG08", "question": "耶疊和西巴第雅誰年長？《歷代志上》第二十六章開頭是在安排哪一項工作的班次？", "answer": "耶疊年長。這裏列的是守門的班次。", "units": ["1ch.26.1", "1ch.26.2"], "eligible": "neither", "kind": "control"}
]
```
