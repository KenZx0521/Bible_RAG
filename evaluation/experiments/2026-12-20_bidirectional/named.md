# 雙方具名的親屬稱謂 IX 組

本組是 I 組開封後追加的事後診斷。依 `named_plan.md` 單獨評閱與報告，和主評估分開計算。

## 原典與選材

本機 RCUV 原典位於 `/mnt/ollama-data/bible_rag_store/layers/text/text@247eafe44b02/`。按 `books.jsonl` 核對書名，逐組查讀 `verse_units.jsonl` 的經文。每對共用同章的 `unit_key`，列在兩題各自的 `units`。依本目錄 `holdout.md` 所述的歷輪題庫與 I 組核對，避開舊配對。十二組共二十四位具名人物。書卷、經節及個別人名可能與舊題重疊。選材集中在對親屬身分有明確記載的段落，多數出自舊約，無法據此推估開放問答表現。

## 判讀方式

每組兩題維持甲、乙的姓名順序。第一題 `forward` 問甲如何稱呼乙，答乙是甲的誰。第二題 `reverse` 問甲是乙的誰，稱謂方向隨句式反轉。按經文明示的親屬用語、性別、排行和親子關係判斷，接受同義稱呼。只答共同關係而未分清方向，不算完整答對。參考答案後附的推導供核對。兩題均對才計為一對正確。

```json
[
  {"qid":"IX01","group":"IXG01","eligible":"forward","kind":"具名親屬稱謂","question":"按《創世記》第二十九章，拉結該怎麼稱呼利亞？","answer":"利亞是拉結的姊姊。拉班的兩個女兒中，利亞年長，拉結年幼。","units":["gen.29.16"]},
  {"qid":"IX02","group":"IXG01","eligible":"reverse","kind":"具名親屬稱謂","question":"按《創世記》第二十九章，拉結是利亞的什麼人？","answer":"拉結是利亞的妹妹。拉班的兩個女兒中，利亞年長，拉結年幼。","units":["gen.29.16"]},
  {"qid":"IX03","group":"IXG02","eligible":"forward","kind":"具名親屬稱謂","question":"按《創世記》第三十六章，提幔該怎麼稱呼亞大？","answer":"亞大是提幔的祖母。亞大生以利法，提幔是以利法的兒子。","units":["gen.36.10","gen.36.11"]},
  {"qid":"IX04","group":"IXG02","eligible":"reverse","kind":"具名親屬稱謂","question":"按《創世記》第三十六章，提幔是亞大的什麼人？","answer":"提幔是亞大的孫子。亞大生以利法，提幔是以利法的兒子。","units":["gen.36.10","gen.36.11"]},
  {"qid":"IX05","group":"IXG03","eligible":"forward","kind":"具名親屬稱謂","question":"按《歷代志上》第四章，希拉該怎麼稱呼伊提南？","answer":"伊提南是希拉的兒子。希拉是亞施戶的妻子之一，伊提南列在希拉的兒子中。","units":["1ch.4.5","1ch.4.7"]},
  {"qid":"IX06","group":"IXG03","eligible":"reverse","kind":"具名親屬稱謂","question":"按《歷代志上》第四章，希拉是伊提南的什麼人？","answer":"希拉是伊提南的母親。希拉是亞施戶的妻子之一，伊提南列在希拉的兒子中。","units":["1ch.4.5","1ch.4.7"]},
  {"qid":"IX07","group":"IXG04","eligible":"forward","kind":"具名親屬稱謂","question":"按《撒母耳記下》第十三章，她瑪該怎麼稱呼押沙龍？","answer":"押沙龍是她瑪的哥哥。經文稱押沙龍為她瑪的胞兄。","units":["2sa.13.1","2sa.13.20"]},
  {"qid":"IX08","group":"IXG04","eligible":"reverse","kind":"具名親屬稱謂","question":"按《撒母耳記下》第十三章，她瑪是押沙龍的什麼人？","answer":"她瑪是押沙龍的妹妹。經文稱押沙龍為她瑪的胞兄。","units":["2sa.13.1","2sa.13.20"]},
  {"qid":"IX09","group":"IXG05","eligible":"forward","kind":"具名親屬稱謂","question":"按《列王紀上》第四章，所羅門該怎麼稱呼便‧亞比拿達？","answer":"便‧亞比拿達是所羅門的女婿。便‧亞比拿達娶了所羅門的女兒她法。","units":["1ki.4.1","1ki.4.11","1ki.4.30","1ki.4.31"]},
  {"qid":"IX10","group":"IXG05","eligible":"reverse","kind":"具名親屬稱謂","question":"按《列王紀上》第四章，所羅門是便‧亞比拿達的什麼人？","answer":"所羅門是便‧亞比拿達的岳父。便‧亞比拿達娶了所羅門的女兒她法。","units":["1ki.4.1","1ki.4.11","1ki.4.30","1ki.4.31"]},
  {"qid":"IX11","group":"IXG06","eligible":"forward","kind":"具名親屬稱謂","question":"按《歷代志上》第七章，亞米忽該怎麼稱呼拉但？","answer":"拉但是亞米忽的父親。拉但是他罕的兒子，亞米忽是拉但的兒子。","units":["1ch.7.26"]},
  {"qid":"IX12","group":"IXG06","eligible":"reverse","kind":"具名親屬稱謂","question":"按《歷代志上》第七章，亞米忽是拉但的什麼人？","answer":"亞米忽是拉但的兒子。拉但是他罕的兒子，亞米忽是拉但的兒子。","units":["1ch.7.26"]},
  {"qid":"IX13","group":"IXG07","eligible":"forward","kind":"具名親屬稱謂","question":"按《歷代志上》第二章，拿坦業該怎麼稱呼亞比篩？","answer":"亞比篩是拿坦業的外甥。拿坦業是洗魯雅的兄弟，亞比篩是洗魯雅的兒子。","units":["1ch.2.13","1ch.2.14","1ch.2.15","1ch.2.16"]},
  {"qid":"IX14","group":"IXG07","eligible":"reverse","kind":"具名親屬稱謂","question":"按《歷代志上》第二章，拿坦業是亞比篩的什麼人？","answer":"拿坦業是亞比篩的舅舅。拿坦業是洗魯雅的兄弟，亞比篩是洗魯雅的兒子。","units":["1ch.2.13","1ch.2.14","1ch.2.15","1ch.2.16"]},
  {"qid":"IX15","group":"IXG08","eligible":"forward","kind":"具名親屬稱謂","question":"按《歷代志上》第四章，亞施戶該怎麼稱呼拿拉？","answer":"拿拉是亞施戶的妻子。拿拉是亞施戶的兩位妻子之一。","units":["1ch.4.5"]},
  {"qid":"IX16","group":"IXG08","eligible":"reverse","kind":"具名親屬稱謂","question":"按《歷代志上》第四章，亞施戶是拿拉的什麼人？","answer":"亞施戶是拿拉的丈夫。拿拉是亞施戶的兩位妻子之一。","units":["1ch.4.5"]},
  {"qid":"IX17","group":"IXG09","eligible":"forward","kind":"具名親屬稱謂","question":"按《歷代志上》第二十六章，利法益該怎麼稱呼約亞？","answer":"約亞是利法益的叔父。利法益的父親示瑪雅是長子，約亞是第三子，是示瑪雅的弟弟。","units":["1ch.26.4","1ch.26.5","1ch.26.6","1ch.26.7"]},
  {"qid":"IX18","group":"IXG09","eligible":"reverse","kind":"具名親屬稱謂","question":"按《歷代志上》第二十六章，利法益是約亞的什麼人？","answer":"利法益是約亞的姪子。利法益的父親示瑪雅是長子，約亞是第三子，是示瑪雅的弟弟。","units":["1ch.26.4","1ch.26.5","1ch.26.6","1ch.26.7"]},
  {"qid":"IX19","group":"IXG10","eligible":"forward","kind":"具名親屬稱謂","question":"按《尼希米記》第十一章，毗拉利該怎麼稱呼巴施戶珥？","answer":"巴施戶珥是毗拉利的曾祖父。從毗拉利往上依次是暗洗、撒迦利亞、巴施戶珥。","units":["neh.11.12"]},
  {"qid":"IX20","group":"IXG10","eligible":"reverse","kind":"具名親屬稱謂","question":"按《尼希米記》第十一章，毗拉利是巴施戶珥的什麼人？","answer":"毗拉利是巴施戶珥的曾孫。從毗拉利往上依次是暗洗、撒迦利亞、巴施戶珥。","units":["neh.11.12"]},
  {"qid":"IX21","group":"IXG11","eligible":"forward","kind":"具名親屬稱謂","question":"按《歷代志下》第十一章，耶利摩該怎麼稱呼瑪哈拉？","answer":"瑪哈拉是耶利摩的女兒。瑪哈拉是大衛的兒子耶利摩的女兒。","units":["2ch.11.18"]},
  {"qid":"IX22","group":"IXG11","eligible":"reverse","kind":"具名親屬稱謂","question":"按《歷代志下》第十一章，耶利摩是瑪哈拉的什麼人？","answer":"耶利摩是瑪哈拉的父親。瑪哈拉是大衛的兒子耶利摩的女兒。","units":["2ch.11.18"]},
  {"qid":"IX23","group":"IXG12","eligible":"forward","kind":"具名親屬稱謂","question":"按《路加福音》第三章，拿順該怎麼稱呼亞蘭？","answer":"亞蘭是拿順的祖父。拿順的父親是亞米拿達，亞米拿達的父親是亞蘭。","units":["luk.3.33"]},
  {"qid":"IX24","group":"IXG12","eligible":"reverse","kind":"具名親屬稱謂","question":"按《路加福音》第三章，拿順是亞蘭的什麼人？","answer":"拿順是亞蘭的孫子。拿順的父親是亞米拿達，亞米拿達的父親是亞蘭。","units":["luk.3.33"]}
]
```
