# docs/ 文檔地圖

論文實驗從 [RESEARCH_ARCHITECTURE.md](RESEARCH_ARCHITECTURE.md) 進入。線上系統見 [ARCHITECTURE.md](ARCHITECTURE.md)。建資料、載入或切換 build 見 [rebuild_pipeline.md](rebuild_pipeline.md)。

| 位置 | 性質 | 更新規則 |
|------|------|----------|
| [RESEARCH_ARCHITECTURE.md](RESEARCH_ARCHITECTURE.md) | 論文主架構、查詢入口、逐題基準與實驗沿革 | 隨研究基準更新 |
| [ARCHITECTURE.md](ARCHITECTURE.md) | 全景架構：語料、ragdata 各層、release／build、loader 與握手、線上檢索、KG 範圍、評估、舊結果的適用範圍（文件索引見其 §12） | 隨系統演進更新 |
| [rebuild_pipeline.md](rebuild_pipeline.md) | 重建管線操作手冊：`pipeline run`、各層閘門、推導檔、promote／回滾、unload、四套測試 | 隨管線演進更新 |
| `records/` | 執行、決策、驗證紀錄，檔名帶日期（`YYYY-MM-DD_主題.md`，與 `paper/record/` 同慣例） | **不可變**：只新增、不回改 |
| `archive/` | 被取代的歷史架構快照 | 不再更新，僅供考古與論文對照 |
| `reference/` | 評估參考資料：RAG 指標方法論筆記、原 100 題人讀版 | 題庫以根目錄 `ground_truth.json`（v1）與 `ground_truth.v2.json`（v2）為準 |

## 與現行系統直接相關的紀錄

| 紀錄 | 內容 |
|------|------|
| [2026-12-20_r18.md](records/2026-12-20_r18.md) | r18 實體消歧、多子問及選擇性核對，部署與回滾 |
| [2026-12-20_r17.md](records/2026-12-20_r17.md) | r17 實驗選項、預備及正式環境驗證、回滾方式 |
| [2026-12-20_experiments.md](records/2026-12-20_experiments.md) | 154 題完整作答、引用、盲評與十一輪後端比較 |
| [records/2026-12-18_r16.md](records/2026-12-18_r16.md) | r16 多人物路由部署、預設行為、驗證與回滾配對 |
| [records/2026-12-17_kin_events.md](records/2026-12-17_kin_events.md) | 依事件辨識未具名人物，分離經文、角色與稱謂的影響，含兩輪對照及誤接反例 |
| [records/2026-12-17_kin_checked.md](records/2026-12-17_kin_checked.md) | 親屬圖譜的人物補讀、同名消歧與多子問核對，55 題雙輪對照、3 題後續測試與查詢入口 |
| [records/2026-12-17_kin_evidence.md](records/2026-12-17_kin_evidence.md) | 停用人工修訂後的自動判向、王朝消歧與補邊，55 題雙輪生成、單題查詢及驗證 |
| [records/2026-12-17_kin_auto.md](records/2026-12-17_kin_auto.md) | 35 題自動親屬問答、舊卡重放、人物與關係修訂、8 題新家譜、方向判定及走圖分流 |
| [records/2026-12-17_kg_ablation.md](records/2026-12-17_kg_ablation.md) | 九組走圖檢索消融、一般題末位替換、親屬圖路徑與原文及推導句的生成對照 |
| [records/2026-12-17_kg_rag_review.md](records/2026-12-17_kg_rag_review.md) | r15 圖譜與 RAG 審視，含一般題末位替換重放、V3 證據與走圖路徑查核、下一輪實驗設計 |
| [records/2026-10-31_brute_force_audit.md](records/2026-10-31_brute_force_audit.md) | 架構暴力解稽核：四處暴力解（事件附加槽、book_anchor 釘選、B-lite 單章分支、2-C 段號改寫）、Δ 的效度問題、建議 |
| [records/2026-10-08_rebuild_handoff.md](records/2026-10-08_rebuild_handoff.md) | 分層重建的交接：Kay 的決定、資料與服務現況、已驗證結果、下一步、陷阱。新 session 從這裡開始 |
| [records/2026-10-07_e0_notes.md](records/2026-10-07_e0_notes.md) | E0a（sparse 退役）與 E0b（查詢端 tokenizer 修正） |
| [records/2026-10-03_graph_auxiliary_review.md](records/2026-10-03_graph_auxiliary_review.md) | 圖譜輔助化審查：事件註冊表附加槽的依據 |
| [records/2026-10-03_graph_benchmark_validity_audit.md](records/2026-10-03_graph_benchmark_validity_audit.md) | 圖譜 benchmark 效度審查 |

`records/` 裡 2026-10-07 以前的 KG 優化與補丁批次紀錄（P0、排序融合層、第 0 批、W0、W1 等），描述的是已退役的 legacy 系統，只供歷史對照。

## store 上的文件

重建設計書與稽核報告不在 repo，放在 store `/mnt/ollama-data/bible_rag_store/reference/`：

- `DESIGN.md`：設計書 v1.1，含 D 編號決策與閘門定義；
- `REPORT.md`：2026-10-07 稽核報告。

## 其他位置

- 評估框架與工具：[`../evaluation/README.md`](../evaluation/README.md)。
- 論文素材另見 [`paper/record/`](../paper/record/README.md)：docs 記「做了什麼、怎麼做」，paper/record 記「發現了什麼、怎麼寫進論文」。Rounds 0–3 的適用範圍見 [ARCHITECTURE §10](ARCHITECTURE.md#10-舊結果的適用範圍)。
