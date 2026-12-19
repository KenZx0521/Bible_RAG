# R2 指定書卷和章號的親屬題

## 來源與抽樣

查閱本機和合本修訂版 `/mnt/ollama-data/bible_rag_store/layers/text/text@247eafe44b02/`，依 `books.jsonl` 核對書名，依 `verse_units.jsonl` 查閱原文。每題的 `units` 引用支持答案的 `unit_key`。涉及某章未曾交代的資料時，結論只適用於該章。

沿用 [第三輪保留題](holdout.md) 列出的舊題比對範圍，另比對第三輪題目及 [跨家系壓力測試](transfer.md)。人工從不同書卷挑選八個未曾作為核心考題的家庭，依原典順序排列。每組兩題都明列書名和中文章號，省略節號。按實際問到的親屬配對區分家庭，較遠的親族、同名者或敘事背景仍可能共用。選題與定答案時未查閱系統程式、模型答覆或評分，未改動先前題集。

## 預先判斷與限制

八題 `direct` 只問可由該章確認的具名人物親屬關係，列為 `checked`。另八題 `control` 附加非親屬問題，或要求章內未交代的細節，列為 `neither`。每次親子相傳算一代。推斷長幼採用長子等明確稱謂，單憑並列順序不足以判斷。每組兩題共享背景與證據，宜按組解讀。八卷都出自舊約，涵蓋的章節與問法有限，僅供小型補充驗證。

## 題目

```json
[
  {"qid": "R01", "group": "RG01", "question": "《創世記》第二十五章裏，尼拜約是基達的哥哥還是弟弟？", "answer": "尼拜約是基達的哥哥。兩人都是以實瑪利的兒子，尼拜約是長子。", "units": ["gen.25.13"], "eligible": "checked", "kind": "direct"},
  {"qid": "R02", "group": "RG01", "question": "只看《創世記》第二十五章，尼拜約和基達誰年長？兩人出生相差幾年？", "answer": "尼拜約是長子，比基達年長。這一章沒有交代兩人的出生年份或相差幾歲。", "units": ["gen.25.13"], "eligible": "neither", "kind": "control"},
  {"qid": "R03", "group": "RG02", "question": "按《民數記》第二章的記載，蘇利沙代是示路蔑的誰？", "answer": "蘇利沙代是示路蔑的父親。", "units": ["num.2.12"], "eligible": "checked", "kind": "direct"},
  {"qid": "R04", "group": "RG02", "question": "《民數記》第二章說蘇利沙代和示路蔑是甚麼關係？其中哪一位作首領，帶領哪個支派？", "answer": "蘇利沙代是示路蔑的父親。作首領的是示路蔑，他帶領西緬支派。", "units": ["num.2.12"], "eligible": "neither", "kind": "control"},
  {"qid": "R05", "group": "RG03", "question": "《列王紀上》第四章提到的她法和便‧亞比拿達是甚麼關係？", "answer": "她法是便‧亞比拿達的妻子。", "units": ["1ki.4.11"], "eligible": "checked", "kind": "direct"},
  {"qid": "R06", "group": "RG03", "question": "《列王紀上》第四章說便‧亞比拿達是她法的誰？名單把他列在哪個山岡？", "answer": "便‧亞比拿達是她法的丈夫，名單把他列在多珥山岡。", "units": ["1ki.4.11"], "eligible": "neither", "kind": "control"},
  {"qid": "R07", "group": "RG04", "question": "照《列王紀下》第十五章，比加轄是迦底的哪一輩後人？中間那一代叫甚麼名字？", "answer": "比加轄是迦底的孫子。中間一代是米拿現，他是迦底的兒子、比加轄的父親。", "units": ["2ki.15.17", "2ki.15.23"], "eligible": "checked", "kind": "direct"},
  {"qid": "R08", "group": "RG04", "question": "根據《列王紀下》第十五章，迦底是比加轄的誰？比加轄在撒馬利亞作王多久？", "answer": "迦底是比加轄的祖父，兩人之間是米拿現。比加轄作王兩年。", "units": ["2ki.15.17", "2ki.15.23"], "eligible": "neither", "kind": "control"},
  {"qid": "R09", "group": "RG05", "question": "《歷代志上》第二章裏，亞比孩是亞辦的甚麼人？", "answer": "亞比孩是亞辦的母親。", "units": ["1ch.2.29"], "eligible": "checked", "kind": "direct"},
  {"qid": "R10", "group": "RG05", "question": "按《歷代志上》第二章，亞比孩是亞辦和摩利的誰？能看出這兩個孩子誰先出生嗎？", "answer": "亞比孩是兩人的母親。這章列出兩人的名字，沒有明說誰先出生。", "units": ["1ch.2.29"], "eligible": "neither", "kind": "control"},
  {"qid": "R11", "group": "RG06", "question": "《歷代志下》第十八章中的米該雅，從音拉這邊算是他的甚麼人？", "answer": "米該雅是音拉的兒子。", "units": ["2ch.18.7"], "eligible": "checked", "kind": "direct"},
  {"qid": "R12", "group": "RG06", "question": "《歷代志下》第十八章怎樣交代米該雅和音拉的親屬關係？以色列王為甚麼說自己恨米該雅？", "answer": "米該雅是音拉的兒子。王說米該雅向他說預言總是說凶言，不說吉語。", "units": ["2ch.18.7"], "eligible": "neither", "kind": "control"},
  {"qid": "R13", "group": "RG07", "question": "《尼希米記》第十一章裏，從亞瑪帥往上數幾代才到音麥？請從近到遠列出中間各代。", "answer": "往上數四代才到音麥。中間依次是亞薩列、亞哈賽、米實利末。", "units": ["neh.11.13"], "eligible": "checked", "kind": "direct"},
  {"qid": "R14", "group": "RG07", "question": "只根據《尼希米記》第十一章，能說明音麥比亞瑪帥高幾輩，並列出亞瑪帥父母兩人的名字嗎？", "answer": "音麥比亞瑪帥高四輩。亞瑪帥的父親是亞薩列，這章沒有記下母親的名字。", "units": ["neh.11.13"], "eligible": "neither", "kind": "control"},
  {"qid": "R15", "group": "RG08", "question": "《耶利米書》第三十六章把古示和猶底寫在同一條家系裏。古示是猶底的祖父還是曾祖父？", "answer": "古示是猶底的曾祖父。", "units": ["jer.36.14"], "eligible": "checked", "kind": "direct"},
  {"qid": "R16", "group": "RG08", "question": "《耶利米書》第三十六章說猶底是古示的誰？王派猶底去取書卷時，他從哪一個人的屋裏取來？", "answer": "猶底是古示的曾孫。他從文士以利沙瑪的屋裏取來書卷。", "units": ["jer.36.14", "jer.36.21"], "eligible": "neither", "kind": "control"}
]
```
