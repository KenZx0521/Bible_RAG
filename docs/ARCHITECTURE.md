# Bible RAG 系統架構

本文記錄線上服務。自 2026-12-17 起，論文以 [D1 檢索、親屬核對及事件推理](RESEARCH_ARCHITECTURE.md) 為主架構，實驗查詢入口和現行 API 分開執行。

> **2026-12-20 更新**。prod 與 staging 均使用映像 r18 和 `b20261218_cea0f690`。部署驗證與回滾方式見 [r18 紀錄](records/2026-12-20_r18.md)。
>
> 後端提供 15 個預設關閉的核對與補查選項，涵蓋經節補查、親屬路徑、生成後驗證與雙向稱謂查證。r18 的[選擇性核對](../evaluation/experiments/2026-12-20_selective_review/README.md)會在 `retrieval_stats.evidence_review` 記錄結果。詳見[比較結果與限制](records/2026-12-20_experiments.md)。`use_bidirectional_kin` 在既有作答後按原有經節檢查方向，處理紀錄見 `retrieval_stats.bidirectional_kin`。
> **數字來源**：store `/mnt/ollama-data/bible_rag_store/` 的層檔案與 release 逐檔計數，每個數字都標明出自哪個 build 或哪一層版本。R1 build 是 `b20261008_6daa4f31`；R2 build 是 `b20261008_e05d3e55`（2026-10-08 建置、載入並通過 verify）。
> **相關文件**：操作手冊 [rebuild_pipeline.md](rebuild_pipeline.md)；現況與交接 [records/2026-10-08_rebuild_handoff.md](records/2026-10-08_rebuild_handoff.md)；設計書與稽核報告在 store 的 `reference/DESIGN.md`（v1.1）、`reference/REPORT.md`。

---

## 目錄

1. [系統概觀](#1-系統概觀)
2. [語料](#2-語料)
3. [資料層（ragdata）](#3-資料層ragdata)
4. [release 與 build](#4-release-與-build)
5. [載入、服務與握手](#5-載入服務與握手)
6. [線上檢索](#6-線上檢索)
7. [KG 的範圍](#7-kg-的範圍)
8. [部署](#8-部署)
9. [評估](#9-評估)
10. [舊結果的適用範圍](#10-舊結果的適用範圍)
11. [版本現況](#11-版本現況)
12. [文件索引](#12-文件索引)

---

## 1. 系統概觀

Bible RAG 是繁體中文聖經問答系統。所有資料都從 66 卷 PDF 重建：

- `ragdata` 把 PDF 建成 7 個內容定址的資料層：src、text、struct、emb、kg0、events、route。
- 7 層組成一份 release，以 `build_id` 命名。
- 一個 loader 把 release 投影到三處：PostgreSQL schema `b{build_id}`、Qdrant collection `passages__{build_id}`、契約目錄 `contracts/{build_id}/`。
- `rag_meta.serving` 決定 backend 服務哪個 build；backend 啟動時與三處做嚴格握手，不符就不服務。

線上檢索是 BGE-M3 dense 檢索加 cross-encoder 重排與排序融合，依 R1–R6 路由組合候選。R3–R6 與 fallback 另外透過 Neo4j 走圖並產生親屬卡（§7.1）；事件註冊表附加槽讀靜態契約檔。現行 build 比下圖多 relations 與 graph 兩層，見 [rebuild_pipeline.md §3](rebuild_pipeline.md)。

```mermaid
flowchart LR
    PDF["bible_pdf/<br/>66 卷 PDF（RCUV）"] --> SRC["src<br/>S0–S1 抽取"]
    SRC --> TEXT["text<br/>S2–S4 解析、互驗、errata"]
    TEXT --> STRUCT["struct<br/>S5 pericope／passage／chunk"]
    STRUCT --> EMB["emb<br/>S6–S7 BGE-M3 向量"]
    STRUCT --> KG0["kg0<br/>K0 名稱（L0）"]
    STRUCT --> EV["events<br/>K1 事件（L1）"]
    KG0 --> ROUTE["route<br/>K4 路由詞表"]
    EV --> ROUTE
    EMB & ROUTE --> REL["release<br/>releases/{build_id}.json"]
    REL --> LOAD["loader<br/>load／verify"]
    LOAD --> PG[("PostgreSQL<br/>schema b{build_id}")]
    LOAD --> QD[("Qdrant<br/>passages__{build_id}")]
    LOAD --> CT["contracts/{build_id}/"]
    META[("rag_meta.serving")] --> BE["backend（FastAPI）<br/>啟動時嚴格握手"]
    PG & QD & CT --> BE
```

圖中只畫主要依賴：struct、kg0、events、route 也都讀 text 層，release 收全部 7 層。

| 元件 | 技術 |
|------|------|
| 資料管線 | `ragdata/`（在 `scripts/.venv` 執行）；共用程式在 `packages/ragcommon/`（ids、books、refs、versification、encoder、routing） |
| PDF 抽取 | `mutool` 1.23.10；以 `pdftotext` 24.02.0 互驗 |
| 結構化資料 | PostgreSQL 15（`pgvector/pgvector:pg15` 映像；R1 起不使用向量欄位） |
| 向量檢索 | Qdrant v1.13.2，只有 dense |
| 嵌入 | BAAI/bge-m3，1024 維 |
| 重排 | BAAI/bge-reranker-v2-m3（cross-encoder） |
| 生成 LLM | 可切換：vLLM、Ollama、Claude、OpenAI、Gemini；映像 r9 起用 vLLM 服務 `google/gemma-4-E4B-it`（BF16，HF revision `ee0ef602`，thinking 開），r8 以前是 Ollama `gemma4:e4b-it-q8_0` |
| Backend | FastAPI + uvicorn，Docker 容器 |
| 評估 | `evaluation/`：檢索指標、faithfulness、coverage、RAGAS |

---

## 2. 語料

- **版本**：`bible_pdf/` 的 66 卷 PDF 是**和合本修訂版（RCUV）上帝版**。PDF 版權頁寫「新標點和合本」，但內文是 RCUV（稽核 REPORT §2.2，G04）。舊文件與論文寫「新標點和合本」，以此更正。
- **舊管線的缺陷**：舊管線經 `convert_bible_pdf.py` 轉成 `bible_md/` 再解析。稽核（REPORT G01、G02）查出以下問題：
  - 缺經文 268 節、4,446 字，另有 67 節只少了「（細拉）」；
  - 116 篇詩篇篇題全部沒有收錄；
  - 有 10 個幽靈節；
  - `bible_md/` 另有 39 行沒有紀錄的人工修改。
- **重建後**：全部直接從 PDF 抽取，上述缺損都已補回。`bible_md/` 只用來做 G-DIFF 對帳（唯讀副本在 store 的 `reference/bible_md/`），與它的差異 100% 可歸類。
- **errata**：PDF 中 25 處 Big5 E04x 誤字全部更正。`text_pdf` 保留 PDF 原字，`text` 用正字。裁決記在 `config/registries/errata.yaml`；其中無法判定字形的 6 處由 Kay 選定。

---

## 3. 資料層（ragdata）

每層都依內容定址：`{layer}@{sha12}`，同樣的輸入建出同樣的位元組。每層要先通過自己的 build 閘門才寫入 store，寫入後再用全部 required 閘門驗一次。逐層的輸入、閘門與指令見 [rebuild_pipeline.md](rebuild_pipeline.md) §3。

下表數字出自 release `b20261008_6daa4f31` 的各層（R1）。R2 build `b20261008_e05d3e55` 沿用其中 src、text、struct、emb、kg0 五層的同一版本，只換掉 events 與 route，數字列在表後。

| 層（版本） | 階段 | 內容與計數 |
|---|---|---|
| src（`src@6a2ece2277ff`） | S0–S1 | source manifest，與逐卷的 PDF 抽取結果 |
| text（`text@247eafe44b02`） | S2–S4 | 書 66、章 1,189；**unit 31,021**，其中 70 個是合併節；**slot 31,103**，含 30,951 present、141 merged、11 個缺號槽（omitted_variant）；詩篇篇題 116 與卷分隔 5（同在 chapter_texts，共 121）；標題 2,603；註腳 1,013；說話者 33；平行經文引用 987；errata 25 |
| struct（`struct@d8d432b4df15`） | S5 | pericope 2,610；passage 2,773，其中 169 個超過 768 token、要再切；chunk 433；verse_index 31,021；legacy id 對照 34,241 |
| emb（`emb@ae5525447eda`） | S6–S7 | 嵌入記錄 **34,058**：verse 31,021、未切的 passage 2,604、chunk 433；向量放在 `.vectors` 附件；附編碼指紋 |
| kg0（`kg0@14e68c8344b1`） | K0 | names 2,926、extra_spans 17,100、parallel_links 1,072 |
| events（`events@904becb6ccd9`） | K1 | 事件 33、錨點 178 個 passage（R1 的機械轉換版） |
| route（`route@5c397e2df007`） | K4 | 路由詞 348（R1 用 legacy 凍結詞表） |

R2 build `b20261008_e05d3e55` 的兩層：

| 層（版本） | 依賴 | 內容與計數 |
|---|---|---|
| events（`events@01401ecad19a`） | text、struct | 事件 **31**、錨點 179 個 passage；來源是人工註冊表 `config/registries/events.yaml`（v2） |
| route（`route@c31c88e4681e`） | text、kg0、events | 路由詞 3,298（可路由 3,253）：kg0 名稱 2,926、省略「‧」的寫法 219、書名 84、事件觸發詞 37、查詢別名 17、divine_refs 15；另有排除語境 28 條 |

**節的模型。**
- **unit**：PDF 的一個節號標籤。合併節（例如 `gen.24.29-30`）是一個 unit，涵蓋多個 slot。
- **slot**：節位。缺號槽（11 個）是本譯本從缺的節：其中 10 個舊管線曾當成有經文的幽靈節（如徒8:37），另一個是路17:36。查這些節時，backend 回「本譯本此節從缺」並附註腳。
- 扣掉缺號槽是 31,092 個節位。舊文件的「31,031 節」「31,102 節全覆蓋」都包含幽靈節，不能當不變量（REPORT G12）。

**嵌入文字**沿用舊格式字串（template `v1c`），只修正填進去的值：
- passage 與 chunk：`{書名} 第{章}章 {標題} ({verse_range}節)：{content}`；
- verse：`{書名} 第{章}章 {標題} 第{n}節：{經文}`。

verse 記錄指回它所屬的 passage。

**ids**：
- pericope 的 id 形如 `pc:act.9.1`，passage 形如 `ps:gen.1.1`，chunk 形如 `ck:gen.1.1~gen.1.22`，verse 記錄形如 `vs:gen.1.1`。
- 文法由 `ragcommon.ids` 定義，backend 與 evaluation 共用。

---

## 4. release 與 build

- `ragdata pipeline run` 依序建 text（含 src）、struct、emb、kg0、events、route，再組裝 release；加 `--load`、`--verify` 時接著載入並驗證。
- `releases/{build_id}.json` 記錄：
  - 各層版本與摘要；
  - 層間依賴；
  - 每個契約檔的 sha256；
  - 計數；
  - `kg_enabled`。
- release 檔唯讀，同內容重寫是 no-op。
- `build_id = b{YYYYMMDD}_{release_sha 前 8 碼}`；日期取 HEAD 的 commit 日期，可用 `--date` 固定。
- **決定性**：同一個 commit 跑兩次，build_id 相同、7 層全部重用，約 6 分鐘。
- release 的 `layers.identity` 與 `layers.relations` 是 null，`kg_enabled` 是 false：L2、L3 不建（§7）。
- **現有 build**：
  - R1：`b20261008_6daa4f31`。
  - R2：`b20261008_e05d3e55`。本分支的 `pipeline run --load --verify` 重用了 src、text、struct、emb、kg0 五層，只新建 events 與 route。這兩層不同，所以 release_sha 與 build_id 也不同。

---

## 5. 載入、服務與握手

### 5.1 一個 loader，三個投影

`ragdata load` 把一份 release 寫進新的命名空間。目標已存在就拒絕；同一份 release 已登記時標 `reused`，不重載。

| 投影 | 內容 |
|---|---|
| PostgreSQL schema `b{build_id}`（例如 `bb20261008_e05d3e55`） | 單一交易寫入 19 張表：<br/>text：books、chapters、verse_units、verse_slots、chapter_texts、headings、footnotes、speakers、parallel_refs；<br/>struct：pericopes、passages、chunks；<br/>KG：names、extra_spans、parallel_links、events、event_anchors；<br/>另有 embedding_records 與 build_info。<br/>並在 `rag_meta.builds` 登記一列。<br/>R2 build 的 events 31 列、event_anchors 179 列；R1 build 是 33 與 178；其餘各表兩個 build 相同 |
| Qdrant `passages__{build_id}` | 34,058 個 dense 點（1024 維，兩個 build 相同），payload 帶 kind、passage_id、pericope_id、start_key／end_key 等 |
| `contracts/{build_id}/` | backend 讀的契約檔與 `manifest.json`（逐檔 sha256） |

**契約檔**：
- R1 build：`routing_lexicon.json`（v1）、`event_registry.json`、`event_registry.v1compat.json`、`encoder_fingerprint.json`、`books.json`、`verse_index.json`、`ref_aliases.json`、`legacy_ids.jsonl`。
- R2 build：`routing_lexicon.json` 改為 v2，`event_registry.json` 改為 variant R2，新增 `query_aliases.json`，不再有 v1compat。

**驗證**：`ragdata verify` 跑 G-PROJ C1–C6 與 G-SCHEMA.pg，從三處讀回，逐 id、逐欄位與 release 比對。C6 另要求凍結的 GT v2 指向本 release 的文字層。

**卸載**：`ragdata unload` 只刪該 build 的 schema、`rag_meta.builds` 列、collection 與契約目錄；正在服務的 build 一律拒絕。

### 5.2 promote 與 rag_meta.serving

- `ragdata promote --env {prod|staging} --build <id> --image <digest>` 把 (build_id, 映像 digest) 寫進 `rag_meta.serving`，並在同一交易附加一筆到 `rag_meta.serving_history`。
- `--rollback` 退回上一筆。
- prod 一律要加 `--yes-prod`。
- 操作細節見 [rebuild_pipeline.md](rebuild_pipeline.md) §6。

### 5.3 backend 啟動與握手

backend 只在啟動時讀一次 `rag_meta.serving` 中 `RAG_ENV` 那一列。`RAG_BUILD_ID` 只能核對，不能改選。啟動時檢查下列各項，任一項不符都算握手不符：

1. build 解得出來；設了 `RAG_BUILD_ID` 時要相等；
2. schema 的 `build_info` 指名這個 build；
3. Qdrant collection 存在，點數等於 `rag_meta.builds.points`；
4. 契約目錄的 manifest 指名這個 build，每個檔都符合 manifest 的 sha256；
5. KG build 要帶得出 `kg_meta.json`；Neo4j 不在握手內，連不上或沒有這個 build 的圖都照常服務，只是不走圖（`/api/v1/health` 的 `graph` 欄位回報）；
6. 編碼器探針等於契約的指紋，包括 tokenizer sha、probe ids sha、unk 數與句對模板；
7. 路由詞表（v2）、查詢別名表與事件註冊表（variant R2）都能解析。

結果：

- 任一項不符時，`/api/v1/health` 回 503 並列出不符項，backend 不服務資料。`STRICT_BUILD_CHECK=true`（預設）時啟動失敗。
- 事件註冊表的錨點不在 passages 裡時，也會啟動失敗。
- backend 不核對映像 digest。
- R2 映像拒絕 R1 build（詞表 v1、registry variant R1、沒有 `query_aliases.json`）；R1 映像也讀不了 v2 詞表。

---

## 6. 線上檢索

進入點是 `POST /api/v1/query`（`backend/routers/query.py`）。

```mermaid
flowchart TD
    Q["問題"] --> REF["經文引用偵測<br/>utils/question_refs.py＋ragcommon.refs"]
    REF --> SIG["信號偵測<br/>契約的路由詞表 v2 + ragcommon.routing 比對器"]
    SIG --> RT{"R1–R6 / fallback"}
    RT --> POOL["候選池<br/>（各帶策略先驗 weight）"]
    POOL --> WALK["R3–R6、fallback：走圖與親屬卡<br/>走到的段落併入候選池（§7.1）"]
    WALK --> RR["bge-reranker-v2-m3<br/>對整個候選池打分"]
    RR --> FUSE["排序融合<br/>fused = 0.7·rerank + 0.3·weight"]
    FUSE --> PIN["chapter pin、book_anchor pin"]
    PIN --> TOPK["top-k（預設 5）"]
    TOPK --> BLK["R2／R5：章級 block（B-lite）<br/>觸發時整章排最前，其餘重排"]
    BLK --> SLOT["R3–R6、fallback：滿額時<br/>第 k 名讓給走圖段落（§7.1）"]
    SLOT --> AUX["R3／R4／R5：事件註冊表附加槽<br/>在 top-k 之後最多附加 1 段"]
    AUX --> KW["關鍵字留一格（§6.5.1）<br/>卡片做完後最後再接 1 段"]
    KW --> GEN["LLM 依 context 生成"]
```

### 6.1 路由信號

- 書名、人名、地名、事件觸發詞都來自 serving build 的契約 `routing_lexicon.json`。R2 的詞表由 K4 從 PDF 各層編出：kg0 名稱與省略「‧」的寫法、divine_refs、查詢別名、事件觸發詞、書名。
- 查詢別名（`config/registries/query_aliases.yaml`，17 條）把使用者常用的舊拼法對到 RCUV 寫法，例如 古列→塞魯士、推羅→泰爾、死海→鹽海。它們只用於路由，不進 KG。
- 比對器只有 `ragcommon.routing` 一份，K4 閘門與 backend 共用：
  - 先遮住全書名；
  - 每個出現處都是候選，除非排除表在該語境否決它；
  - 由最長的先取，同長取最左，不與已取的重疊；
  - 每個命中帶回該詞的全部目標，比對器不在其中做選擇。
- 人物與地點依不同目標計數，型別由 K4 決定，backend 沒有自己的型別規則。
- [新版 K4 詞表](../evaluation/experiments/2026-12-18_r3/README.md) 優先採用既有型別。缺少型別時，從經文的親屬關係與直接發言判斷人物候選，排除常用作國族或地名的名稱。證據不足時保留空型別。R6 接收尚未分流的 kg0 名稱，包含單人、地名與未分類名稱。只有特殊稱謂時沿用原規則。
- r16、r17、r18 使用 `route@d785434cacc3`。前版 r15 及原論文基準用的 `route@c31c88e4681e` 把無型別名稱算作地名，事件附加槽只開給 R4、R5。
- R1 build 用的是 legacy 凍結詞表，來源是舊 `entity_dicts.py` 等檔案的凍結結果。

### 6.2 路由與候選組合

依序判斷：

| 路由 | 條件 | 候選組合（weight，`backend/config.py`） |
|---|---|---|
| R1 | 有「書＋章＋節」 | `verse_direct`（PG 直查）＋所屬段落 `verse_owner` ＋ dense 補滿 k；查無結果時改走 R2 |
| R5 | 有章引用且點名多卷 | 同下方 R5 |
| R2 | 有「書＋章」、沒有節 | `sql_chapter`（設定 0.9，實際 1.0）＋ dense（0.6）；再依 §6.4 換成章級 block |
| R5 | 點名多卷 | dense（0.65）＋只有章的引用時加 `sql_chapter`（設定 0.85，實際 1.0）＋ `book_anchor` ＋ `sql_supplement`（0.4）；再依 §6.4 換成章級 block |
| R3 | 兩個以上不同的人物候選目標 | dense（0.65，不拉平 dense 臂的先驗）＋ `book_anchor` ＋ `sql_supplement`（0.5） |
| R4 | 事件觸發詞 | 同 R3 |
| R6 | 地名或其餘 kg0 名稱 | 同 R3 |
| fallback | 以上皆無 | dense ＋ `book_anchor` |

- R3、R4、R6 共用第一輪候選檢索和權重。只有 R3 可再用 `person_pair` 補查人物共現段落（§7.1）。題目同時命中多人和事件時，優先走 R3，仍可附加事件錨點。
- **dense**：BGE-M3 查詢向量搜尋 `passages__{build_id}`，取 top-20。命中 verse 記錄時改用它所屬的 passage，所以同一 passage 的 verse 與 passage 命中會去重成一個候選。內文由 PG 批次取回。
- **策略標籤**：路由的 dense 臂標成 `hybrid_hybrid`（verse 命中 0.70、其他 0.65）；semantic_only 基線與 book_anchor 標成 `semantic`。兩者搜尋同一個 collection。`hybrid_hybrid` 只是沿用舊標籤，讓 E0a 能逐位比對，沒有 sparse。
- **book_anchor**：問題點名書卷時，每卷各做一次限定該卷的 dense 搜尋。
- **sql_supplement**：從候選池的前三章補抓同章的 passage。
- **sql_chapter 的權重**：章查詢的候選本身帶 weight 1.0，`route_weights` 只會往上調，所以表中的 0.9／0.85 從未生效。

### 6.3 sparse／hybrid 已退役

- 舊系統宣稱 dense＋BM25 sparse 以 RRF 融合（collection `bible_embeddings_hybrid`，`HYBRID_SEARCH_ENABLED=true`），但實際上**從沒跑過**。backend 的 qdrant-client 限 `<1.9.0`（實裝 1.8.2），沒有 `query_points`；日誌顯示 541/541 次都退回 dense，標籤卻仍寫 hybrid（REPORT G28）。
- 所以 Rounds 0–3 全部是 dense-only。
- E0a 正式退役 sparse 臂：與 prod 比 500 題，路由相同的 497/497 題結果逐位相同。
- 服務路徑不再有 sparse 向量與 CKIP 斷詞。BM25 只剩關鍵字留一格（§6.5.1，程式預設關閉，prod 與 staging 由 compose 開啟），不進候選池。

### 6.4 重排、融合與 pin

- 融合開啟（`RAG_RANK_FUSION_ENABLED=true`）時，先對**整個候選池**重排，再依 `fused = (1−α)·rerank + α·weight`（α=0.3）排序。
- 多卷問題每卷最多保留一個 book_anchor。
- chapter pin：使用者點名「某書 N 章」時，保證該章至少 2 段留在 top-k。只有 weight ≥ 0.85 的候選合格；章範圍只取第一章（R2／R5 的 ≤3 章範圍改由章級 block 處理，見下）。
- book_anchor pin：單卷問題無條件 pin 該卷的段落；多卷問題只 pin 排名中缺席的書卷，每卷一段。最多 2 段。
- R1 查到經節時，`verse_direct` 與所屬段落固定排在最前面，不重排、不 pin；其餘候選去掉和它們同節的之後才重排、融合、補滿 k。R1 查無結果改走 R2 時照 R2 排序。reranker 失敗時改依 weight 排序，錯誤記在 `strategy_errors`。
- `route_weights` 只會把候選 weight 提高到該值；R3/R4/R6 的 dense 設 0.65，不再把 dense 臂 verse 命中 0.70／其他 0.65 的差距抹平（2026-10-29 前是 0.7）。
- 舊的 EQ-pin、graph uncertainty pin、keyword-exact event pin 都隨 Neo4j 移除。

**章級 block（B-lite，`utils/retrieval/chapter_blocks.py`，2026-10-29）**：只在 R2／R5。

- 範圍：只有章的引用，且跨 ≤3 章（單章或「書 a-b 章」，b−a ≤ 2）。超過 3 章的範圍照舊（只 pin 第一章）。
- 觸發：上面算完的 top-k 之後，只要有一個範圍內的引用是章範圍，或某個單章有段落不在 top-k，就觸發；沒觸發時 top-k 逐位不變。
- 觸發後：範圍內每一章（最多 k 章）換成一個 block，排在最前，不重排、不 pin。其餘 k−（block 數）格從去掉這些章的候選池重新排序與 pin。block 的書卷算進多卷 book_anchor gate 的已出現書卷。
- 單章內文超過 4,000 字時不做 block：它的段落以 `sql_chapter`、weight 1.0 進池，由 chapter pin 保 2 段。
- 不做跨章 block（B2）：標頭只能寫一章。
- block：
  - id 是章 key（`rom.8`，`ragcommon.ids` 的 chapter）；
  - `kind="chapter"`，`strategy="chapter_block"`；
  - `member_ids` 依正典順序列出成員段；
  - `start_key`／`end_key` 是首段起點到末段終點，可能是半節（`1co.12.31b`），所以不用 `vr:`；
  - 內文是各段「【標題】＋經文」以空行接起；
  - 標頭是 `[i] 書 第N章 (首節-末節節)`，不帶標題。
- 觸發時 `strategies_used` 多一個 `chapter_block`。PG 查章失敗時記在 `strategy_errors["chapter_block"]`，top-k 不變。
- R1 也讀只有章的引用（verse_retriever），但不經過這一步；semantic_only 也不經過。
- 評估：slot 類指標（vrec、anchor coverage）照 start_key／end_key 對到整章，等於成員段聯集，量尺碼與 metric_version 都不變（仍是 4d0826bb8d14）。MRR、hit 等以 source 為單位的指標會把 block 當一段算，要先用 `member_ids` 拆回成員段。

### 6.5 事件註冊表附加槽

觸發條件，全部成立才觸發：

- 路由是 R3、R4 或 R5；
- top-k 已滿；
- `use_graph` 開啟，且 `graph_strategies` 含 `"event_registry"`（預設 `["event_registry", "graph_walk", "kin_card", "kin_read"]`；`kin_read` 見 §7.2，r15 起才有）；
- 問題原文（遮掉書名後）含有註冊表的觸發詞：先比 `pdf_terms`，再比外部別名。

行為：

- 觸發後，在 top-k **之後**附加最多 `RAG_EVENT_REGISTRY_SLOTS`（預設 1）個不在 top-k 的錨點 passage。章級 block 的成員段算在 top-k 內。
- 附加段標成 `strategy="event_registry"`，沒有 rerank 或 fused 分數。
- `retrieval_stats.event_registry_events` 回報觸發的事件 ev id。
- top-k 本身與關閉附加槽時逐位相同。
- 註冊表是契約檔 `event_registry.json`，不查 Neo4j。
- 回應的 `graph_trace` 逐項記錄圖譜側實際執行的操作（走圖、親屬卡、附加槽、王朝年表卡、GEN 卡）；≥2 跳才算圖譜走訪，附加槽是一跳查表。

依據：2026-10 的圖譜稽核發現，人工整理的事件錨點是唯一量得到價值的圖譜訊號；讓圖譜候選進池競爭，擠掉的 gold 和帶進來的一樣多。見 [records/2026-10-03_graph_auxiliary_review.md](records/2026-10-03_graph_auxiliary_review.md)。

#### 6.5.1 關鍵字留一格（`utils/retrieval/keyword_slot.py`，2026-11-06 上 staging，2026-11-11 上 prod）

- 在所有結果（top-k、走圖那一格、事件附加段）**之後**再接一段：BM25 前 30 名中，第一個不與結果共節的段落或 chunk。標成 `strategy="keyword"`、`found_by=["keyword"]`，weight 0，沒有 rerank 或 fused 分數。
- 不進重排候選池，top-k、排序與重排次數都和關閉時相同。
- 卡片做完才接上：年表卡的種子讀的是沒有這一格的結果。
- 索引：啟動時從該 build 的 `embedding_records`（passage 與 chunk，3,037 筆）建 Okapi BM25（k1 1.2、b 0.75），詞是每段連續中文或英數字的相鄰兩字。文字和嵌入用的相同，含「書名 第N章 標題 (a-b節)：」表頭。只用 numpy。
- 開關：`RAG_KEYWORD_SLOT`（程式預設 false；`docker-compose.yml` 與 `docker-compose.staging.yml` 都設 true，staging 可用 `STG_KEYWORD_SLOT=false` 關）；單次請求可用 `use_keyword_slot` 覆寫；semantic_only 預設不加；與 `use_graph` 無關。
- `retrieval_stats.keyword_slot` 回報 `{id, rank, score, looked_at}`，關閉時是 null；查 PG 失敗記在 `strategy_errors["keyword"]`，不加這一格。評估端把 `keyword` 當附加來源（`evaluation/src/validity.py`）。
- 依據（開發集探索性，store `reports/keyword_eval_20261104/`）：113 題複雜題 coverage +0.054（全在 new82），一般題 +0.008（區間含 0），faithfulness 未見下降。與實驗 a1／ha1 逐題重放 1,252 列，挑到的段落全部相同。

### 6.6 生成與其他端點

- **R3 逐節標示出處**預設關閉。單次請求設 `use_r3_evidence=true`，省略時沿用 `RAG_R3_EVIDENCE`。有檢索結果且走 R3 生成時，將經文行首的節號換成 `【書名 章:節】`，保留合併節，取消段號與段號誤作章號的事後修正。提示要求核對同名人物、依時間串聯經文並逐項引證。親屬題或附親屬卡時另提供稱謂方向、代數與中間人數對照。這些是給模型的提示，無法保證推論或引用正確。[開發集成對評測](../evaluation/experiments/2026-12-18_r3/evidence_results.md)記錄了效果及限制。
- `retrieval_stats.r3_evidence_used` 表示本次是否採用 R3 逐節出處。`include_context=true` 且回傳來源時可檢查實際段落。此選項獨立於 `person_pair`。僅檢索、其他路由、王朝卡和創世記年歲卡維持原流程。
- **R3 親屬代數計算**隨逐節出處模式啟用，需要開啟圖譜及 `kin_card`。關鍵字補查後、模型讀題前，`utils/kg/kin_calc.py` 對支援的完整問句查詢具名人物與有向親子路徑。直系稱謂、家譜中間人數、父親的伯叔各有不同證據要求。僅從圖譜的 `P` 角色無法推知性別。直系題可用 PostgreSQL 補讀圖譜邊指向的經節，保留原本檢索段落及順序。詳見[判定規則與實測](../evaluation/experiments/2026-12-18_r3/kin_results.md)。
- **兄弟姊妹與旁系**由 `utils/kg/kin_descriptions.py` 核對完整問句和檢索段落，辨認具名人物、家譜中的兒子、受聘的少年或同行的孩子。`kin_family.py` 以人物 ID 和經節核對親子、手足及長幼。可由 PostgreSQL 補讀圖譜指定的證據及家譜章首。兩個孩子共用一段家系時，追蹤紀錄保留兩條親子邊，`hops` 取最長路徑。詳見[四個新增案例和限制](../evaluation/experiments/2026-12-18_r3/family_results.md)。
- **家譜名單**可協助辨別同名人物。手足題若有多位候選，須由同節名單及圖譜鎖定唯一一對人物。四步堂親路徑須在同章核對兩人分屬不同父親，且兩位父親同列為一人的兒子。名單中下一位是誰、能否單憑次序推定長幼或單憑同列推定同母，則直接核對檢索經文，記為 `hops=0`。詳見[判定範圍與回歸測試](../evaluation/experiments/2026-12-18_r3/generalization/improvements.md)。
- 成功時 `aux_card.seed_source` 為 `calculated`。單條證據由後端直接組成答案，追蹤記為 `injected="answer"`。多條證據由模型安排順序，記為 `injected="prompt"`，排序無效時保留原順序。後端保留每條陳述、出處和最終答案。未通過核對時沿用原本的卡片及生成流程。嘗試紀錄見 `retrieval_stats.kin_calculation` 與 `graph_trace` 的 `kin_calculation` 項目，僅計入實際走過的圖譜邊。
- **生成**：top-k 段落排成 `[N] 書名 第N章 - 標題 (節)` 加經文；章級 block 是 `[N] 書名 第N章 (節)`，各段標題在內文裡。系統提示要求只依提供的段落作答、標出處、用繁體中文。無檢索結果時直接回覆找不到。
- **R1 的詩篇篇題**：查詩篇首段（從第 1 節開始的段落）的經節時，`verse_direct` 的內文第一行是該篇篇題（`chapter_texts` 的 superscription），和首段段落本身的寫法一致；其他段落的經節不加。這只用於檢索 context，`/verse` 照舊不回篇題。
- **生成後處理**：Ollama client 把字面印出的 `<0xNN>` byte token 串解回 UTF-8（gemma4 GGUF 的 byte token 型別是 NORMAL；vLLM 用 HF tokenizer 解碼，沒有這個問題）；`utils.citations` 把被寫成章號的段號改回該段的章（例如段 [3] 是約翰福音 14 章，「約翰福音 3:16」改成 14:16）。只有該書該章不在任何段落、卡片證據或問題中，且段 [N] 是同一卷、含那一節時才改。
- **請求旗標**：
  - `retrieval_only`：跳過生成；
  - `include_context`：每個 source 附上生成器看到的區塊；
  - `semantic_only`：只走 dense 基線；
  - `use_graph`、`graph_strategies`、`fusion_alpha`：可對單一請求覆寫設定。
- **其他端點**：
  - `GET /api/v1/verse/{book_id}/{chapter}[/{verse}]`：查合併節時回整個 unit，查缺號槽時回「本譯本此節從缺」並附註腳；
  - `GET /api/v1/entity/{id}`：回 410（D-08）；
  - `GET /api/v1/health`：回報握手結果與編碼指紋。

### 6.7 刻意保留、尚未改的 legacy 行為

R1 與 R2 都保留這兩項：

- 章範圍只取第一章（R2／R5 只剩超過 3 章的範圍如此，§6.4）；
- 策略標籤 `hybrid_hybrid`。

R1 另保留 legacy 凍結詞表，R2 已把它換成 PDF 版詞表（§6.1）。其餘每項要在後續 release 各自用 A/B 量測後再改。

embedder 查詢端與 reranker 的 tokenizer 已在 E0b 修正，見 §10。

---

## 7. KG 的範圍

Kay 2026-10-08 決定：**P5 取消**，KG 只到 L0 與 L1。舊的身分層與關係層退役，不重建。2026-11-02 Kay 重開圖譜線，從 PDF 另建 graph 層，見 §7.1。

| 層 | 內容 | 狀態 |
|---|---|---|
| L0 名稱（kg0） | PDF 底線名稱正規化後的 names 2,926，另有 extra_spans、平行經文連結 | 已建；R2 的路由詞表以它為主體 |
| L0 結構 | 書、章、節、pericope、passage、chunk、平行經文 | 已建（text、struct 層） |
| L1 事件（events） | 人工註冊表：事件、以 pericope 宣告的錨點、PDF 觸發詞、外部別名 | 已建：<br/>R1：33 事件（機械轉換、內容凍結）；<br/>R2：31 事件（`events.yaml` v2；`ev0003`、`ev0014` 併入 `ev0002`「掃羅的轉變」） |
| L2 身分、L3 關係 | entities、mentions、規則關係 | **不建**（P5 取消） |

**退役的舊 KG**：
- 實體 9,124 個、MENTIONS、37 型語意邊、CROSS_REFERENCES 250,418 條（多數是 TSK 串珠），以及實體向量（`bible_entities`）。
- 稽核（REPORT G37、G50）指出：沒有身分層；語意邊的精確率約 0.25。

**正式服務自 2026-12-20 起使用 r18 和 `b20261218_cea0f690`**
- 服務端透過 Neo4j 走圖與查親屬（§7.1），`/api/v1/entity` 仍回 410（D-08）。
- 舊的 Neo4j 容器、volume 與 compose 服務已在 R1 上線後刪除（2026-10-08）；現在的 Neo4j 是 2026-11-02 新建的，只存 `ragdata kg-project` 的投影。

### 7.1 圖譜線（2026-11-03 上 staging，2026-11-11 上 prod）

目前 prod 與 staging 使用 r18 配合 `b20261218_cea0f690`。沿用前版 `graph@46c0eefacbf2`，Neo4j 投影含 42,504 個節點及 95,573 條邊，其中 Person 1,888 個、PARENT_OF 1,494 條。r13 加入關鍵字留一格，r14 加入問句引用解析，r15 加入親屬題讀題，r16 修正多人物分流，r17 加入選用的證據與答案核對，r18 增加實體消歧、多子問及選擇性核對。下方走圖量測使用 r12，r15 的讀題結果見 §7.2。

R3–R6 與 fallback 在排序之前執行已啟用的圖譜策略。`use_graph=false`、`semantic_only`、R1、R2、不帶圖譜的 build 都送 0 條 Cypher。Neo4j 不可用時照常回答，`retrieval_stats` 記下 `skip_reason`。

- **走圖（`utils/retrieval/graph_walk.py`）**：種子是問題字面專名與 dense 前 10 段，兩輪 spreading activation，最多回 10 段進候選池。重排照常決定排序，但滿額時第 k 名讓給重排最看好、且和其餘段落不重疊的走圖段落（`with_slot`）。第二跳的段落和問題字面不像，只靠重排進不來；只換一格，所以 context 大小仍是 k。
- **親屬卡（`utils/kg/kin_card.py`）**：親屬線索要緊接問題寫出的人名（「耶戶的曾孫」）才出卡。代名詞不算：問題用描述指人時，「他」不是題目寫出來的任何一個名字。卡片走生成端的 `aux_card`，和王朝卡、GEN 卡互斥。
- **R3 人物共現（`utils/retrieval/person_pair.py`）** 預設關閉。啟用後取題目中前六個不同且指向單一 `nm:` 目標的人名，以一條唯讀查詢找出至少含其中兩人的段落。排除候選池已持有的段落，依涵蓋人名數、同節共現次數、段落 ID 排序，最多補五段。依 0.65 權重參加重排，沒有保留名額。只讓排名最高的共現段落優先競爭，其餘移到隊尾供結果不足時補位。詳見[對照結果和限制](../evaluation/experiments/2026-12-18_r3/README.md)。

**模型不在 event loop 上跑**（`utils/model_thread.py`）：嵌入和重排在單一專用執行緒。放在 event loop 上時，併發 3 題就有 72% 的走圖逾時（`QUERY_S` 0.8 s 被別題的模型計算耗盡，Neo4j 本身只要約 8 ms）。任何圖譜臂的數字都先看 `graph_usage` 的實際走圖題數，主架構跳過超過 5% 會紅字警告。

已知資料限制：誤併（亞撒利雅、約哈難、以實瑪利、沙龍、基納斯）、未併（可拉、以利加拿）；同名跨約群分開（大衛 2 筆、雅各 9 筆）；卡片分不出父母（寫「父母之一」）；葉忒羅、保羅、巴拿巴沒有 Person。

**量測（開發集，設計就是看這批題選的）**：`evaluation/experiments/2026-11-03_kg_walk_eval/complex_eval.py`，113 題複雜關係題，G、G2 與 N、N2 各兩輪取平均，判分 Haiku 5.5：答案涵蓋率對「同流程不走圖」+0.045（CI .009～.082），對 semantic +0.048（CI .009～.086）。結果在 store `reports/kg_walk_eval_20261103/complex_r12/`。

**500 題（一般題，各臂一輪，與 113 題無重疊）**：`run_eval.py`，r12，結果與分析腳本在 store `reports/kg_walk_eval_20261103/r500/`。

| 答案涵蓋率 | 主架構 G | 不走圖 N | semantic S | G−N | G−S |
|---|---|---|---|---|---|
| 全部 500 題 | .6753 | .6814 | .6401 | −.0061（CI −.017～+.005） | +.0352（CI .016～.055） |
| R1、R2 179 題（不走圖） | .8335 | .8388 | .7220 | −.0054 | +.1115（CI .069～.157） |
| R3–R6、fallback 321 題 | .5871 | .5936 | .5944 | −.0065（CI −.022～+.008） | −.0072（CI −.024～+.009） |

321 題全部走到圖、沒有跳過，197 題走圖段落進了前 k。節召回 G−N −.0132（CI −.022～−.006，12 升 32 降）；走圖段落進前 k 的 197 題中 26 題下降、7 題上升（例：「好撒馬利亞人」排第 5 的 `luk.10.25` 被換成 `1ki.21.1`，答案變拒答）。所以對 semantic 的勝出來自明寫引用的路由，不是走圖；走圖那一格只在複雜關係題有增益，對一般題檢索有小幅傷害。輸入相同的 232 題 G−N +.0035（CI −.011～+.018）。

### 7.2 親屬題讀題（`kin_read`，映像 r15，2026-12-09 上 prod）

§7.1 的親屬卡只認「親屬線索緊接問題寫出的人名」。題目用描述指人（「那位造方舟的人，和……那個人，是什麼親屬關係」）時規則讀不到任何人，不出卡。`kin_read` 是 `graph_strategies` 的第四個策略（預設開），補這一段；映像 r15（量測時的標籤是 r15c6，同一個映像）。只關這一項：`RAG_GRAPH_STRATEGIES` 不列 `kin_read`。不給 `kin_read` 時行為與 r14 逐筆相同（開發題 181 張、樣板題 5,613 張規則卡在真圖譜上比對，0 差異）。

流程是一條線，模型只負責讀，關係一律從圖上算：

1. **要不要讀**（`graph_stage.reads_kin`）：規則卡沒找到東西，而且題目在引號外有親屬詞或「關係」。
2. **讀題**（`kin_read.read`）：把題目和要拿來回答的前 k 段交給生成端的 gemma，問一次：題目問的是誰的親屬關係、段落裡哪一節說明他是誰。回 JSON（名字＋節號、親屬詞），不作答。設定 `KIN_READ_THINKING`、`KIN_READ_MAX_TOKENS`（4000）、`KIN_READ_TIMEOUT_S`（45）。
3. **驗證**（`kin_read.borne_out`）：題目自己寫出的名字直接成立；其餘的名字要在所引的那一節裡以人名的讀法寫出來（「拿單」不算寫在「約拿單」裡）。兩個人的題要題目真的在問關係；一個人的題要有一個單一親屬詞。「是誰的兒子」反向走；有疑問詞但讀不出方向的不走。
4. **圖上定位與路徑**（`kin_card.build_read`）：用節號在同名紀錄裡挑人，算最短路徑。
5. **結論行**（`kin_terms.conclusion`）：把路徑合成一句稱謂（「結論：依上列關係，甲 是 乙 的子女」）。規則卡在最單純的問法下也加這一行。

**結論行是卡片在斷言，只在有把握時下；其餘只列路徑，或不出卡。** 每一條都是實測出過錯卡才加的：

| 情形 | 處理 |
|---|---|
| 另一對同名的人也連得上 | 只列路徑 |
| 讀題給的節沒有任何紀錄握有 | 加一行說明、不下結論；節裡寫到這筆紀錄的近親才放行；單人題直接不出卡（`read_verse_unheld`） |
| 兩個名字有任何一個沒有讀到節 | 只列路徑（另一邊會靠最短路徑挑同名紀錄：「先知拿單」被說成大衛的兒子） |
| 路徑經過兩筆同名紀錄、同父母又同子女、直系中間隔一段婚姻、沒有專名的路徑 | 只列路徑 |
| 規則卡：題目除了兩個名字和問法還寫了別的（頭銜、書名、後面多一句） | 只列路徑 |
| 複合親屬詞（母舅、妻兄）、省略「的」又接著問別的（是誰兒子又是誰的孫子）、「娶的是誰的女兒」 | 不出卡 |

讀題沒有產生卡片的原因記在 `retrieval_stats` 的 `kin.skip_reason`：`read_not_kinship`、`read_relation_not_asked`、`read_not_borne_out`、`read_no_word`、`read_verse_unheld`、`read_no_json`（想到 token 用完）、`read_timeout`、`read_error`（供應端失敗）、`read_unsupported`。任何一種都不會讓請求失敗。

已知限制（都在資料層，不在程式端針對個別人物補）：

- 圖譜把不同人的經文歸到同一筆（約 10 筆，如約瑟 `e001793`、拿單 `e000497`），也有錯邊（希勒家→舍伯那）。
- 新約家譜的人在圖上另有一筆（沒有身分層），寫出名字的兩人題常被判成「另一對也連得上」而不下結論。
- `mention_units` 不全，許多（名字, 節）沒有紀錄握有：掉的是結論行或卡片，不是錯卡。
- 小模型同一題兩次的讀法可能不同，也會挑錯人而程式驗不出；量測因此每臂跑兩輪取平均。

**量測（V3 盲測集，2026-12-07，一次；2026-12-14 查證）**：154 題複雜關係題（親屬 35、消歧 39、時序 40、多跳 40；119 單位），題目在實作凍結前沒有被實作者讀過。臂：G 主架構＋讀題、R 不給 `kin_read`（r14 的行為）、N 同流程不用圖譜、S 純語意檢索；G、R、N 各兩輪取平均，Haiku 5.5 判答案涵蓋率。腳本 `evaluation/experiments/2026-12-06_complex_v3/v3_eval.py`，結果在 store `reports/complex_v3_20261206/run_r15c6/`，查證在 `reports/complex_v3_20261206/audit_20261214/report.md`。

| 答案涵蓋率 | 差異 | 95% CI |
|---|---|---|
| G − N（用到圖譜的全部效果） | +0.044 | +0.015～+0.073 |
| G − R，只算提示不同的輪次（讀題的效果） | +0.007 | −0.003～+0.018 |
| R − N | +0.015 | −0.014～+0.043 |
| G − S | +0.095 | +0.059～+0.130 |
| 親屬題 35 題 G − N | +0.059 | +0.008～+0.110 |

均值 G .552、R .523、N .509、S .458；節召回 G＝R .799、N .772、S .728。

**讀題的效果未達顯著。** 全部題目直接相減的 G − R 是 +0.029（+0.009～+0.049），但 154 題裡 139 題送進生成模型的提示在 G 與 R 逐字相同（用量測映像的 `build_messages` 重組比對），讀題碰得到的只有 15 題。那 139 題上的 +0.022 是同一提示重問的離散，不是讀題造成的；只在提示不同的輪次計差是 +0.007。G − N 同樣算法是 +0.043，不受影響。

查證的其他結果（抽樣，每項一位查證者，沒有第二人複核）：

- 讀題問到 68 題、出卡 12–13 題，被問到的題中位多花 9.5 秒。
- 讀題卡 25 張：人對且切題 12 張，同一輪相對沒有讀題 +0.19；每行都對但不是題目問的那層關係 10 張，−0.03；人錯 3 張，其中 1 張下了結論、回答沒有照抄。帶錯回答 5 題，幫到 7 題。
- 規則卡 7 題（r14 的行為）沒有一題人對且切題：4 題的兩端不是題目問的那一對，1 題有一行與經文不符（資料把兩位同名的人併成一筆），2 題不切題。
- 沒出卡的 57 題抽 12 題：9 題該出卡而沒出，卡在資料 6、讀題模型 2、檢索 1。
- 判分抽 12 題盲判：要點層與 Haiku 92.4% 相同，沒有偏向哪一臂。結論錯的回答平均涵蓋率仍有 0.54：涵蓋率不等於答對。

**一般題 500 題（2026-12-14，prod，G 與不給 `kin_read` 的 R 各一臂、同一天判分）：讀題幾乎不作用，也沒有傷害。**

- 被問到 18 題（3.6%），出卡 1 題；兩臂的提示 499 題逐字相同。18 題裡真的在問親屬的只有 4 題，其餘是題目裡有「關係」「兒子」這類字而被問到。
- 涵蓋率 G .6893、R .6890，差 +0.0003（−0.012～+0.013）；strict G .9547、R .9587，差 −0.0041（−0.014～+0.006）。提示不同的那 1 題兩臂同分，讀題造成的差是 0。
- 那 1 張卡（亞伯拉罕的姪兒）人對、每行都對、不切題：單一人卡只列一步的關係，姪兒要走兩步。
- 延遲（單人依序）：r15 中位 15.4 秒，r14 同一批題 14.9 秒。被問到的題多約 6 秒，沒被問到的題沒有變慢。

每臂只量一次；卡片對錯由一人查。報告在 store `reports/m2_m3_r15_20261214/report.md`，待辦與待決定的事在 [records/2026-12-09_kin_read_todo.md](records/2026-12-09_kin_read_todo.md)。V3 已經量過並逐題看過，之後若改實作，它只能當開發集。

---

## 8. 部署

```mermaid
flowchart TB
    subgraph COMPOSE["docker compose"]
        BE["backend :8000<br/>映像內含程式（沒有 code volume）"]
        PG[("postgres<br/>pgvector/pgvector:pg15 :5432")]
        QD[("qdrant v1.13.2<br/>:6333/:6334")]
        OL["vllm :8000（GPU）<br/>gemma-4-E4B-it"]
        NEO[("neo4j 5.26<br/>只綁 loopback")]
    end
    STORE["store contracts/<br/>唯讀掛載到 /contracts"] --> BE
    BE --> PG & QD & OL & NEO
```

| 要點 | 說明 |
|---|---|
| 選 build | backend 依 `RAG_ENV` 讀 `rag_meta.serving`；契約目錄由 `${RAG_STORE}/contracts:/contracts:ro` 掛入（`CONTRACTS_ROOT=/contracts`） |
| 改程式 | 映像內含程式，改 `backend/` 後要重建映像。只 restart 會跑舊映像 |
| 建置快取 | `uv sync` 掛主機 `~/.cache/uv-bible-rag-backend`（`BACKEND_UV_CACHE_DIR`），uv 釘 0.12.0；主機頻寬約 50 KB/s，沒有快取建不起來 |
| 三套環境 | `backend/`（容器）、`scripts/`（ragdata 的執行環境）、`evaluation/` 各有 pyproject.toml |
| staging | `docker-compose.staging.yml` 的 `backend-stg`：:8002，映像由 `STG_IMAGE` 指定（預設 r18），restart `"no"`，握手不符就停在 exited |

2026-12-20 起使用以下容器。

- prod 位於 :8000，映像為 `bible_rag-backend:r18`，服務 `b20261218_cea0f690`。保留 `bible_rag_backend_r17_pin` 供回滾。
- staging（`backend-stg`，:8002）目前是同一配對，要驗下一個 build 時再換。

legacy 的容器、映像、`public` 舊表、舊 Qdrant collection 與 Neo4j 已在 R1 上線、20 題 smoke 通過後刪除（Kay 的決定）。要回到 legacy 只能從 `/mnt/ollama-data/bible_rag_bak/20261007/` 還原。

---

## 9. 評估

- **GT v1**：`ground_truth.json`，500 題，5 型各 100。原本的 100 題標 family `legacy_head`，2026-07-11 擴充到 500 題。v1 不再改動。
- **GT v2**：`ground_truth.v2.json`。
  - 同樣 500 題，引用對齊重建後的文字層：`gold_slots`、`omitted_slots`，節位宇集 `text@247eafe44b02`。
  - 凍結在 `config/gold/gt_v2_freeze.json`（sha `7280bb42…`）。
  - 新 build 只能用 GT v2 評估。
- **工具**：`evaluation/quick_retrieval_eval.py --gt v2`（只跑檢索）、`run_eval.py`（全管線）。
  - 每份結果的 meta 記 `data_build_id`、`gt_version`、`gt_sha` 與編碼指紋。
  - 兩臂 GT 不同時拒絕比較。
  - 計分程式的版本（metric_version）不同時，閘門拒絕比較。
  - 詳見 [evaluation/README.md](../evaluation/README.md)。
- **版本閘門**（預登記，看到結果後不改門檻）：
  - R1：G-NONINF 有三條：C1 是 Δvrec@6 非劣；C2 是 MRR 勝負，即 mean sign(ΔMRR) 的 CI 下界 > −δ_wl；C3 是受損切片 Δvrec@6 ≥ 0。G-ANS 是 200 題子集比 faithfulness strict。見 [evaluation/experiments/2026-10-08_r1/prereg.md](../evaluation/experiments/2026-10-08_r1/prereg.md)，結果見 §11。
  - R2：以 R1 臂為對照。見 [evaluation/experiments/2026-10-09_r2/prereg.md](../evaluation/experiments/2026-10-09_r2/prereg.md)。
    - G-NONINF 的 C1 與 R1 相同。
    - G-NONINF 的 C2 改為 ΔMRR 平均的非劣性（P1）：配對 bootstrap 95% CI 下界 > −max(0.02, 2·B_mrr)；勝負與 sign test 只報告。R1 的 mean sign 判準經診斷是定義錯誤，Kay 2026-10-08 裁決改用 P1（store `reports/r1eval/c2_diagnosis/README.md`）。
    - G-NONINF 的 C3 改為路由改變切片（hard）。
    - G-ANS 與 R1 相同。
    - 另加 G-HELDOUT（held-out 事件題）。

---

## 10. 舊結果的適用範圍

**論文的 Rounds 0–3** 都在下列條件下產生，不能和 R1、R2 的數字直接比較：

- **資料**：legacy 系列資料，今日凍結為擬 build `legacy-20261004`：`public` schema、`bible_embeddings*`、Neo4j。語料缺 268 節與 116 篇篇題，含 10 個幽靈節。
- **題庫**：GT v1。
- **編碼**：serving 端 tokenizer 有 bug（REPORT G28）。backend 用 transformers 5.0.0，沒有做 NFKC，全形標點變成 `<unk>`。
  - embedder：GT 500 題中 499 題的查詢 input_ids 與索引端不一致。
  - reranker：查詢與段落兩側都受影響（RCUV 經文的全形標點同樣變成 `<unk>`），句對分隔也不是標準的 `</s></s>`，只有一個 `</s>`。
- **檢索**：只有 dense（§6.3）。

E0b 修正了 embedder 查詢端與 reranker 的 tokenizer。500 題配對比較：

| 指標 | Δ | 95% CI |
|---|---|---|
| vrec@6 | −0.003 | [−0.013, +0.006] |
| MRR | +0.005 | [−0.012, +0.023] |

兩者的 CI 都包含 0：這是正確性修正，檢索結果沒有可量測的變化。見 [records/2026-10-07_e0_notes.md](records/2026-10-07_e0_notes.md)。

只有同一個 build、同一版 GT 的結果可以互相比較。legacy 架構（Neo4j GraphRAG、三資料庫、建庫 Step 0–10）不再適用。要查舊說明，legacy 版的本文件可用 `git show 2542102:docs/ARCHITECTURE.md` 取得，另見 `archive/` 與 `paper/record/`。

---

## 11. 版本現況

| 版本 | 內容 | 狀態（2026-12-20） |
|---|---|---|
| legacy（`legacy-20261004`） | 舊轉換器語料、`public` schema、`bible_embeddings*`、`bible_entities`、Neo4j | 2026-10-08 R1 上線後刪除；備份在 bak/20261007 |
| R1 `b20261008_6daa4f31` | 全部資料從 PDF 重建；路由詞表是 legacy 凍結版；事件註冊表是機械轉換版（33 事件）；sparse 退役；embedder 查詢端與 reranker 的 tokenizer 已修正；不讀 Neo4j | 2026-10-08 22:40 至 2026-10-09 上 prod，現為 R2 的回滾配對（保留 build 與映像）；評估見下，C2 經 Kay 依揭露值接受 |
| R2 `b20261008_e05d3e55` | 事件註冊表修正版（31 事件）；路由詞表改為 PDF 版加查詢別名（契約 v2）；其餘五層與 R1 相同 | 2026-10-09 至 2026-10-19 上 prod（映像 r2）；評估見下，G-HELDOUT 經 Kay 簽核；prod 20 題 smoke 20/20 |
| `b20261021_dfa1e3e3` | R2 各層加 relations 層（王朝年表卡、GEN 卡），中間版本見 [rebuild_pipeline.md §6](rebuild_pipeline.md) | 2026-10-21 至 2026-11-11 上 prod（映像 r5 到 r9） |
| `b20261103_615c1ceb` | 上一版各層加 graph 層（節點 42,504、邊 95,573），其餘各層相同 | 2026-11-11 起映像 r14，2026-12-09 起映像 r15。r15 為正式環境回滾配對 |
| `b20261218_cea0f690` | 更新路由詞表及依賴該詞表的 relations 層，圖譜沿用前版 | **prod 與 staging** 自 2026-12-18 起搭配 r16，2026-12-20 先換為 r17，再換為 r18 |

R1 評估結果（2026-10-08，store `reports/r1eval/`）：

- **G-NONINF：依預登記 FAIL**，只有 C2 未過（`gate_retrieval.json`）。
  - C1 通過：Δvrec@6 +0.0092 [+0.0026, +0.0164]，門檻 −0.02。
  - C2 未過：mean sign(ΔMRR) +0.004 [−0.0200, +0.0260]，下界等於門檻 −0.0200，不算嚴格大於。只報告的 ΔMRR 是 +0.0028 [−0.0062, +0.0124]，勝 18 敗 16。
  - C3 通過：受損切片 64 題 Δvrec@6 +0.0169 [−0.0089, +0.0465]，門檻 ≥ 0。
  - C2 診斷：逐題歸因沒有 R1 的缺陷；判準本身是定義錯誤，而且這次下界落在門檻上是種子造成的。Kay 2026-10-08 裁決依揭露值接受（比照 E0b 的 D-23），紀錄上 C2 仍是 FAIL。見 `c2_diagnosis/README.md`。
- **G-ANS：PASS**（`gate_answer.json`）。Δstrict −0.0029 [−0.0175, +0.0126]，門檻 −0.0319；三份 n_invalid 都是 0。

R2 評估結果（2026-10-09，store `reports/r2eval/`，核可紀錄 `evaluation/experiments/2026-10-09_r2/APPROVAL.md`）：

- **G-NONINF：PASS**。C1 Δvrec@6 +0.0002 [−0.0016, +0.0026]；C2（P1）ΔMRR −0.0012 [−0.0041, +0.0012]，門檻 −0.02；C3 路由改變切片 34 題 +0.0076。
- **G-ANS：PASS**。Δstrict（R2 − A1）+0.0153 [+0.0024, +0.0309]，門檻 −0.0434；strict 0.9905。
- **G-HELDOUT：SIGNOFF**（觸發 13 題 < 30）。精確率 11/13（R1 9/11），配對 R2 勝 2 敗 0；兩臂同錯 2 題（金牛犢、逾越節的近似負例）。盲寫正例的召回只有 11/43：事件附加槽只認字面觸發詞，提高召回要另做觸發詞變更並用新 held-out 題驗收。

---

## 12. 文件索引

| 文件 | 內容 |
|---|---|
| [README.md](README.md) | docs/ 文檔地圖 |
| [rebuild_pipeline.md](rebuild_pipeline.md) | 重建管線操作手冊：前置環境、`pipeline run`、各層閘門、推導檔、promote／回滾、unload、測試 |
| [records/2026-10-09_r1_r2_rollout.md](records/2026-10-09_r1_r2_rollout.md) | R1、R2 上線與 legacy 清理：結果、裁決、現況、待辦 |
| [records/2026-10-08_rebuild_handoff.md](records/2026-10-08_rebuild_handoff.md) | 重建交接：Kay 的決定、資料與服務現況、已驗證結果、下一步、陷阱 |
| [records/2026-10-07_e0_notes.md](records/2026-10-07_e0_notes.md) | E0a（sparse 退役）與 E0b（查詢端 tokenizer）紀錄 |
| [records/2026-10-03_graph_auxiliary_review.md](records/2026-10-03_graph_auxiliary_review.md) | 圖譜輔助化審查：附加槽的依據 |
| [../evaluation/README.md](../evaluation/README.md) | 評估框架、GT v1／v2、結果 meta |
| store `reference/DESIGN.md`、`reference/REPORT.md` | 重建設計書 v1.1（D 編號決策、閘門定義）與 2026-10-07 稽核報告 |
| [archive/](archive/) | 被取代的歷史架構快照 |
| `paper/record/` | 論文發現紀錄（Rounds 0–3，legacy 條件見 §10） |
