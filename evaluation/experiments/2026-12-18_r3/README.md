# R3 多人物路由修正

版本 `b20261218_cea0f690` 使用 `route@d785434cacc3` 和 `relations@ed47c2186538`，從 `b20261103_615c1ceb` 沿用其餘七層。初評在獨立程序完成，後續隨 [r16 部署](../../../docs/records/2026-12-18_r16.md)到 staging 和正式環境。論文保留主實驗基準，表 XI 另用[逐題檢索分數](retrieval_scores.csv)重建。

**生成評估結論**　[19 題差異題的答案對照](answer_results.md)中，新增共現檢索讓三題從未答對變成部分正確，沒有任何一題進步到完整正確。維持 `person_pair` 預設關閉。

[改用逐節出處與親屬提示](evidence_results.md)後，未開共現檢索時，初評完整正確由 1 題增至 3 題。兩輪重測都能重現西萊雅的同名辨識改善，親屬題仍不穩定。

在 169 題 R3 中，[第一輪親屬代數計算](kin_results.md)涵蓋 3 題。加入[描述式人物辨識與旁系推理](family_results.md)後，關閉 `person_pair` 時可核對 6 題，開啟時 7 題。兩組共 13 份通過完整查詢核對，其他輸入沒有重新生成。

[另抽新家庭的 68 題評估](generalization/README.md)中，完整答對數從 58 題增至 62 題。只加逐節證據也有 62 題。直接問法有 12 題用到計算，改寫的 19 題都未觸發。長幼推斷的錯誤在重測中再現，維持兩項功能預設關閉。

[修正後回歸測試](generalization/improvements.md)中，兩種逐節證據設定各通過 68 題。38 題核對圖譜和經文，30 題直接核對名單。這批題目已參與開發，原始評分另行保留。

## 分流結果

使用[原始題號和路由](../2026-12-17_kg_ablation/scores.csv)核對舊詞表後，以同一份程式重放新詞表。

| 題庫 | R1 | R2 | R3 | R4 | R5 | R6 | fallback | R6 改 R3 | R4 改 R3 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| GT v2 一般題 500 題 | 91 | 88 | 55 | 24 | 35 | 127 | 80 | 54 | 1 |
| V3 複雜題 154 題 | 0 | 0 | 70 | 3 | 2 | 73 | 6 | 69 | 1 |
| 舊開發集 113 題 | 0 | 1 | 44 | 0 | 8 | 55 | 5 | 43 | 1 |

原本三組的 R3 都是 0 題。新版共 169 題改走 R3，其他 598 題路由不變。重跑[走圖消融](../2026-12-17_kg_ablation/README.md)時只替換程序內的路由詞表，使用 staging 原有的經文、向量、圖譜與相同的編碼器。767 題的 JSON 紀錄除路由欄外全部相等，包括各組走圖分數、段落 ID、順序、重排分數及附加段。D1 各組保留 24、3、1 題事件附加段。

另在同一程序呼叫 API 的 `rag_query`，設定 `retrieval_only=true`，對一般題逐題切換新舊詞表及各自的 GEN 檔。500 題的來源欄位、分數、順序、執行策略和事件清單在兩版間全部相同。兩版與 12 月 18 日的 API 歷史輸出各有 498 題的來源 ID 及順序一致。歷史分數有差異，`TOPIC_QUESTION_078`（fallback）有段落更換，`TOPIC_QUESTION_086`（R2）第四、五段對調。兩題都沒有改道路由，跨環境差異的原因尚未確認。

## 規則與限制

- [K4](../../../ragdata/src/ragdata/kg/k4_rules.py) 保留 kg0 明示的型別。沒有型別的名稱若出現在經文親屬關係任一端，或至少兩個不同經節有分句開頭的直接發言，可列為人物候選。沿用圖譜的親屬抽取程式，毋須先建圖或連線至 Neo4j。
- 採用[先前規劃](../../../docs/records/2026-11-02_kg_restore_plan.md)的國族及地名排除方式。名稱出現至少五次，且至少四成後接「人」「王」「地」「支派」等用語時，暫不以整個名稱推定人物。這可能漏掉用作人名的「猶大」或常連著王號出現的人名。
- 2,926 個原始名稱中，1,100 個有 Person 型別、123 個有 Place 型別、1,703 個保留未知。其中 1,086 個人物名稱通過原有的長度和常用字過濾。去掉「‧」的拼法與查詢別名沿用原目標。R3 計算不同目標，尚未解決同名消歧或所有改名情況。
- R6 依 kg0 名稱命中保留 SQL 補查。只有「耶穌」或「法老」等特殊稱謂時，繼續依原規則分流。兩個人物候選和事件同時命中時，R3 仍能取得事件錨點。
- 單獨替換詞表時，R3、R4、R6 的候選檢索與權重相同。第一階段沒有重跑生成或評估人物辨識精確率。路由覆蓋率不能推論答案正確率。

## 第二階段的人物共現檢索

[`person_pair`](../../../backend/utils/retrieval/person_pair.py) 只在 R3 執行，預設關閉。以同一套新版詞表和 GEN 檔，在本機 staging 的獨立程序逐題呼叫 `rag_query`。對照組開啟 `event_registry`、`graph_walk`、`kin_card` 和 `kin_read`，實驗組另加 `person_pair`。兩組都設定 `top_k=5`、`fusion_alpha=0.3`、`use_keyword_slot=true` 和 `retrieval_only=true`。計分包含事件與關鍵字附加段。只有生成時才執行的讀題步驟未啟動。

1. 取題目裡前六個不同的圖譜人名 ID。只取指向單一目標且帶有 Person 型別的名稱。若不足兩個，保留原檢索流程。
2. 通用走圖與親屬卡完成後，以一條 [Cypher](../../../backend/database/cypher.py) 查詢找出同時提及至少兩個目標人名的段落。排除已取得的段落及其分塊，依涵蓋人名數、同節共現的經節數、段落 ID 決定順序，最多補五段。
3. 以 0.65 的先驗權重交給現有重排器。共現段落中，排名最高的一段參與正常競爭，其餘移到隊尾供結果不足時補位。這條策略沒有保留名額，也不增加上下文段數上限。親屬關係的判斷仍由親屬卡負責。

### 實際使用情形

| 題庫 | 走 R3 | 發出共現查詢 | 有新增候選 | 有共現段落入選 | 圖譜查詢時間中位數 |
|---|---:|---:|---:|---:|---:|
| GT v2 | 55 | 40 | 24 | 6 | 1.56 ms |
| V3 | 70 | 67 | 46 | 10 | 1.62 ms |
| 舊開發集 | 44 | 40 | 29 | 3 | 1.62 ms |

169 題 R3 中，22 題涉及「耶穌」「法老」等 `dr.span.*` 稱謂，沒有兩個能連到圖譜 `Name` 節點的不同人名。147 題實際查圖，99 題取得新候選，19 題改變最終來源。其他 598 題的來源、順序和分數在開關兩側完全相同。時間僅計算共現查詢，不含 PostgreSQL 取文、重排與生成。

### 成對比較

一般題按 GT v2 計算經節召回率與錨點覆蓋率。複雜題沿用各題庫的步驟標註，計算每題必要步驟的命中比例，以及所有步驟都命中的題目比例。箭頭左側為對照組，右側為加入共現檢索後的結果。

| 題庫 | 全題庫召回率 | R3 子集召回率 | 全題庫錨點覆蓋率或全步驟命中率 | 召回上升／下降題數 |
|---|---:|---:|---:|---:|
| GT v2（500 題） | 80.10% → 80.15% | 65.50% → 65.94% | 82.75% → 82.80% | 2／0 |
| V3（154 題） | 80.09% → 80.74% | 83.21% → 84.64% | 54.55% → 56.49% | 3／0 |
| 舊開發集（113 題） | 64.29% → 64.07% | 64.73% → 64.17% | 32.74% → 32.74% | 0／1 |

- 一般題 `PERSON_QUESTION_012` 補入列王紀上 18 章 41 節起的段落，`EVENT_QUESTION_055` 補入創世記 45 章 1 節起的段落。後者的經節召回從 16.13% 提高至 34.19%。
- V3 的 `V3_DIS_B09`、`V3_KIN_A13`、`V3_KIN_A19` 各補到原先缺少的一步。全步驟命中從 84 題增至 87 題。
- 開發集 `N_BRL_04` 新增歷代志上 11 章的段落，擠掉原本前五名的撒母耳記下 15 章。關鍵字補查因而改選後者，原來附加的士師記 1 章 22 節起的段落消失，失去第 23 節的證據。四步中從命中兩步降至一步。

第一輪允許多段共現結果自由競爭。`V3_DIS_B24` 有三段進入前五名，導致一個必要步驟的證據被排除。看到結果後才加入上述排序限制，重跑同一批 767 題。兩輪對照組逐題相同，V3 的全步驟命中從第一輪的 86 題提高到第二輪的 87 題。這是探索性分析，仍需獨立題庫與生成評估確認效益。現階段維持原本四個預設策略。

## 本機重跑

原始比較使用 `b20261103_615c1ceb`。下方帶 `--retrieve` 的重放和 `pairs.py` 需要仍服務舊版資料的獨立 staging。現行 r16 可直接執行[家譜回歸測試](generalization/improvements.md#重跑)。核對已提交的論文表格可執行 `evaluation/.venv/bin/python -B paper/tools/december_tables.py --check`，無須切換服務。

從專案根目錄執行。需要與基準相同的本機層檔、三份題庫、舊版契約與專案虛擬環境。以下指令僅將新層寫至評測目錄。

```bash
layers=/mnt/ollama-data/bible_rag_store/layers
out=evaluation/results_route_20261218/layers
text_layer="$layers/text/text@247eafe44b02"
route_layer="$out/route/route@d785434cacc3"
export PYTHONPATH=ragdata/src:packages
scripts/.venv/bin/python -m ragdata build route --store "$out" --text "$text_layer" \
  --kg0 "$layers/kg0/kg0@14e68c8344b1" --events "$layers/events/events@01401ecad19a"
scripts/.venv/bin/python -m ragdata build relations --store "$out" \
  --text "$text_layer" --route "$route_layer"
export PYTHONPATH=packages:backend:evaluation
check=evaluation/experiments/2026-12-18_r3/verify.py
backend/.venv/bin/python "$check" "$route_layer/routing_lexicon.json"
```

用原實驗的 staging 環境重跑全部檢索。需保有本機的原始 JSONL 檔和模型快取。

```bash
export RAG_ENV=staging RAG_BUILD_ID=b20261103_615c1ceb RAG_KEYWORD_SLOT=true
export CONTRACTS_ROOT=/mnt/ollama-data/bible_rag_store/contracts
export NEO4J_URI=bolt://127.0.0.1:7687 POSTGRES_HOST=127.0.0.1 QDRANT_HOST=127.0.0.1
export HF_HOME=/mnt/ollama-data/huggingface HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
backend/.venv/bin/python "$check" "$route_layer/routing_lexicon.json" \
  --retrieve evaluation/results_kg_ablation_20261217
```

沿用上方的環境變數和兩份新層，重跑第二階段。原始來源與逐題分數位於 `evaluation/results_r3_pairs_20261218/single/`。兩個指令都加上 `--uncapped` 可重現第一輪，結果存放在上一層目錄。

```bash
experiment=evaluation/experiments/2026-12-18_r3
backend/.venv/bin/python "$experiment/pairs.py"
PYTHONPATH=packages:evaluation evaluation/.venv/bin/python "$experiment/score_pairs.py"
```

部署時需配對新版 backend 和新版 build。舊版 backend 只用地名信號選 R6，直接換詞表可能讓單人題少了 SQL 補查。只有 `routing_lexicon.json` 及 `gen_names.json` 的契約摘要變動，後者僅更新 `sources` 裡的詞表摘要。先前的詞表和 GEN 檔仍能依原本的摘要通過驗證。
