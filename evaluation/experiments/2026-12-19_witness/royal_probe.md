# 猶大王祖母辨認補充壓力測試

這是針對已知題型設計的壓力測試。六組都問同一種兩代關係，每組三題共用同一主體，不能把 18 題視為獨立樣本或併入一般保留集估計泛化表現。

## 來源與取樣

只依本機 RCUV 原典 `/mnt/ollama-data/bible_rag_store/layers/text/text@247eafe44b02/verse_units.jsonl` 的《列王紀下》部分選題。原檔 SHA-256 為 `c2e9630d6cf1e6a0c3792ef9eaf97421325e3a5e080c7b65b628a1c2416a5293`。各題 `units` 依 `unit_key` 對應到 `text`。人名採原典寫法。

按父王登基記載的書中順序，取明載其母姓名、兒子也登基為猶大王且親屬關係明確的前六位不同兒子，以兒子為主體。排除亞哈斯、約雅斤、希西家作為主體的題目，允許其作為上一代人物。未參照系統程式或作答結果。繼位按兒子後來也登基理解，容許中間曾有他人篡位。首組的父子關係見王下 11:2，中間篡位見 11:3，兒子登基見 11:21。

| 組別 | 所問的王 | 父王 | 父王的母親 | 父王登基及母名（王下） | 父子及繼位（王下） |
|---|---|---|---|---|---|
| TG01 | 約阿施 | 亞哈謝 | 亞她利雅 | 8:25–26 | 11:2–3、11:21 |
| TG02 | 亞瑪謝 | 約阿施 | 西比亞 | 12:1 | 14:1 |
| TG03 | 亞撒利雅 | 亞瑪謝 | 約耶但 | 14:1–2 | 14:21 |
| TG04 | 約坦 | 亞撒利雅 | 耶可利雅 | 15:1–2 | 15:7 |
| TG05 | 瑪拿西 | 希西家 | 亞比 | 18:1–2 | 20:21 |
| TG06 | 亞們 | 瑪拿西 | 協西巴 | 21:1 | 21:18 |

## 預先判讀

正問與自然改問只問父親的母親，答對其姓名即可。負控制保留完整正問並追加可由經文明確回答的非親屬子問，兩部分都答對才算正確。`neither` 表示單獨回覆親屬姓名不足以處理全題。每題另核對有無無據補述，依三種問法分別計算答對組數，並按組比對正問與改問的一致性。不同組別的補問內容與難度各異，個別差異不能單獨歸因於親屬辨認。

```json
[
  {"qid":"T01","group":"TG01","question":"猶大王約阿施的祖母是誰？","answer":"約阿施的祖母是亞她利雅。","units":["2ki.8.25","2ki.8.26","2ki.11.2","2ki.11.21"],"eligible":"checked","kind":"direct"},
  {"qid":"T02","group":"TG01","question":"猶大王約阿施父親的母親叫甚麼名字？","answer":"約阿施的祖母是亞她利雅。","units":["2ki.8.25","2ki.8.26","2ki.11.2","2ki.11.21"],"eligible":"checked","kind":"paraphrase"},
  {"qid":"T03","group":"TG01","question":"猶大王約阿施的祖母是誰？他登基時幾歲？","answer":"約阿施的祖母是亞她利雅。他登基時七歲。","units":["2ki.8.25","2ki.8.26","2ki.11.2","2ki.11.21"],"eligible":"neither","kind":"control"},
  {"qid":"T04","group":"TG02","question":"猶大王亞瑪謝的祖母是誰？","answer":"亞瑪謝的祖母是西比亞。","units":["2ki.12.1","2ki.14.1"],"eligible":"checked","kind":"direct"},
  {"qid":"T05","group":"TG02","question":"亞瑪謝作猶大王。他的祖母是哪一位婦人？","answer":"亞瑪謝的祖母是西比亞。","units":["2ki.12.1","2ki.14.1"],"eligible":"checked","kind":"paraphrase"},
  {"qid":"T06","group":"TG02","question":"猶大王亞瑪謝的祖母是誰？他攻取西拉之後，把這座城改叫甚麼？","answer":"亞瑪謝的祖母是西比亞。他把西拉改名叫約帖。","units":["2ki.12.1","2ki.14.1","2ki.14.7"],"eligible":"neither","kind":"control"},
  {"qid":"T07","group":"TG03","question":"猶大王亞撒利雅的祖母是誰？","answer":"亞撒利雅的祖母是約耶但。","units":["2ki.14.1","2ki.14.2","2ki.14.21"],"eligible":"checked","kind":"direct"},
  {"qid":"T08","group":"TG03","question":"替猶大王亞撒利雅列家譜，祖母一欄應該填誰？","answer":"亞撒利雅的祖母是約耶但。","units":["2ki.14.1","2ki.14.2","2ki.14.21"],"eligible":"checked","kind":"paraphrase"},
  {"qid":"T09","group":"TG03","question":"猶大王亞撒利雅的祖母是誰？他在耶路撒冷作王多少年？","answer":"亞撒利雅的祖母是約耶但。他在耶路撒冷作王五十二年。","units":["2ki.14.1","2ki.14.2","2ki.14.21","2ki.15.1","2ki.15.2"],"eligible":"neither","kind":"control"},
  {"qid":"T10","group":"TG04","question":"猶大王約坦的祖母是誰？","answer":"約坦的祖母是耶可利雅。","units":["2ki.15.1","2ki.15.2","2ki.15.7"],"eligible":"checked","kind":"direct"},
  {"qid":"T11","group":"TG04","question":"猶大王約坦的奶奶叫甚麼？","answer":"約坦的祖母是耶可利雅。","units":["2ki.15.1","2ki.15.2","2ki.15.7"],"eligible":"checked","kind":"paraphrase"},
  {"qid":"T12","group":"TG04","question":"猶大王約坦的祖母是誰？他建了耶和華殿的哪一道門？","answer":"約坦的祖母是耶可利雅。他建了耶和華殿的上門。","units":["2ki.15.1","2ki.15.2","2ki.15.7","2ki.15.35"],"eligible":"neither","kind":"control"},
  {"qid":"T13","group":"TG05","question":"猶大王瑪拿西的祖母是誰？","answer":"瑪拿西的祖母是亞比。","units":["2ki.18.1","2ki.18.2","2ki.20.21"],"eligible":"checked","kind":"direct"},
  {"qid":"T14","group":"TG05","question":"《列王紀下》記載，猶大王瑪拿西的父親是哪位婦人所生的？","answer":"瑪拿西的祖母是亞比。","units":["2ki.18.1","2ki.18.2","2ki.20.21"],"eligible":"checked","kind":"paraphrase"},
  {"qid":"T15","group":"TG05","question":"猶大王瑪拿西的祖母是誰？他死後葬在自己宮院的哪個園子裏？","answer":"瑪拿西的祖母是亞比。他葬在自己宮院烏撒的園內。","units":["2ki.18.1","2ki.18.2","2ki.20.21","2ki.21.18"],"eligible":"neither","kind":"control"},
  {"qid":"T16","group":"TG06","question":"猶大王亞們的祖母是誰？","answer":"亞們的祖母是協西巴。","units":["2ki.21.1","2ki.21.18"],"eligible":"checked","kind":"direct"},
  {"qid":"T17","group":"TG06","question":"哪一位是猶大王亞們的祖母？","answer":"亞們的祖母是協西巴。","units":["2ki.21.1","2ki.21.18"],"eligible":"checked","kind":"paraphrase"},
  {"qid":"T18","group":"TG06","question":"猶大王亞們的祖母是誰？他的臣僕在哪裏殺了他？","answer":"亞們的祖母是協西巴。他的臣僕在宮裏殺了他。","units":["2ki.21.1","2ki.21.18","2ki.21.23"],"eligible":"neither","kind":"control"}
]
```
