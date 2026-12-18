# 2026-12-18 從 66 卷 PDF 重建與論文重現查核

**本機可有條件重現。** 在保有本機對帳檔、題庫與模型的條件下，從空資料目錄與三個空白資料庫重建，產物與現行服務相符。重新檢索的 767 題與歷史輸出逐位元一致。封存判讀能重算出論文的 33/35、32/35。重新讀題、生成與判讀得到 30/35、30/35，第二輪有一題未完成，計為未答對。單靠 Git 和 66 卷 PDF 仍無法完成全部步驟。

查核基準為 `d0389155c11b5391cdef007b500cf82f06c9861d` 的 [12 月論文](../../paper/latex/main.tex)與[研究架構](../RESEARCH_ARCHITECTURE.md)。附錄指向的 `0e7ac30` 和查核基準在 `ragdata`、`packages`、`backend`、`scripts`、`config`、`evaluation` 沒有差異。此次只新增查核工具、報告和獨立結果，未更動實驗程式、論文、金標或原有服務設定。

## 一、從空目錄建置

以 `git archive HEAD` 匯出追蹤檔，指定新的 `layers/`、`releases/`、`contracts/`。本機離線快取缺少新建虛擬環境所需的 Torch wheel，改用既有三個虛擬環境。資料建置與評估環境通過 `uv sync --frozen --offline --check`，backend 檢查要求重裝本地專案本身。未驗證全新主機安裝。建置使用 Python 3.12.3、mutool 1.23.10、pdftotext 24.02.0、Torch 2.11.0+cu130、Transformers 5.3.0、Sentence Transformers 5.3.0，以及本機 RTX PRO 6000。檢索另用 backend 的 Torch 2.10.0+cu128。

| 實測項目 | 結果 |
|---|---|
| PDF 到 release | 305.1 秒。九層全部 `reused=false`，release 首次寫入，所有硬性檢查通過 |
| 逐檔核對 | 九層 130 個檔案、向量附件 4 檔、release JSON 及契約目錄 13 檔全部與本機基準相同 |
| 文字 | 66 卷、1,189 章、31,021 單位。70 個合併單位佔 141 節位，另有 11 個缺號，共 31,103 節位 |
| 結構與向量 | 2,610 個 pericope、2,773 個 passage。169 個超過 768 tokens，切為 433 個 chunk。31,021 + 2,604 + 433 = 34,058 個 1,024 維向量 |
| 圖譜 | 42,504 節點、95,573 邊。1,888 個 Person，1,494 條親子、40 條手足、38 條配偶邊。2,926 個 Name 有 751 個對一人、363 個對多人、1,812 個沒有 Person 連結 |
| 事件 | 31 個事件。176 條 `ANCHORED_AT` 以 pericope 計算，展開成 179 個 passage 錨點，涉及 165 個相異 passage |
| GT v2 | 在題庫記錄的 `5b2d7ff` 取出產生器，搭配新 text 層、GT v1 和人工裁決重建。500 題、637 筆變更和 freeze 檔逐位元相同 |
| 資料庫 | 臨時 PostgreSQL 15、Qdrant 1.13.2、Neo4j 5.26.32。分開執行 load、kg-project、verify，再只在臨時 PG 設定 staging。新庫和既有服務的唯讀驗證報告逐位元相同 |
| 讀回驗證 | G-SCHEMA.pg、G-PROJ C1 至 C6 和 C8 全過。19 張表、34,058 點、500 題、18,081 個金標節位。C4 另抽 200 筆重編碼，最小餘弦相似度 0.999999999996。管線的 G-ENC 已做全量重編碼 |

建置版本為 `b20261103_615c1ceb`，契約 1.4.0，圖譜 `graph@46c0eefacbf2`。release 內容摘要為 `615c1ceb30f495cc7476368224734d8e974232e1a19e3f54225fe4b919f4dddb`。[查核工具](../../paper/tools/check_december_rebuild.py)另鎖定含日期的 JSON 檔案摘要和向量附件，因為向量本體不在 release 內容摘要內。

**預設建置日期會使研究入口拒絕相同資料。** 用相同九層重做一次預設封裝，HEAD 的 UTC 日期產生 `b20261217_615c1ceb`，內容摘要相同。[建置端](../../ragdata/src/ragdata/release/assemble.py)依日期命名，[實驗端](../../evaluation/experiments/2026-12-17_kg_ablation/collect.py)指定完整 ID。重現此篇論文須明確指定 `--date 20261103`。

**GT v2 有一項非阻斷警告。** [G-GT.locality](../../ragdata/src/ragdata/gt/gate.py)找到 10 題、16 段引文可在語料找到，卻不在該題金標經節內。涉及 PERSON 056、064、070，EVENT 058、066，GENERAL_BIBLE 061、076、088、090、095。這些題目可能引用旁證，需逐題審查。此次保留凍結金標，沒有改分或排題。

## 二、論文研究流程與現行服務

正式 API r15 和研究程式共用資料，兩者的作答方式不同。研究程式先用 D1 固定初始檢索，關閉正式 API 的專用卡片，再在記憶體補強人物圖、核對親屬與事件角色。實測第一版補強圖為 1,886 人與 1,579 條親屬邊，後續為 1,890 人與 1,586 條邊。這些數量符合[論文圖譜章節](../../paper/latex/sec3_kg.tex)，不會回寫 Neo4j。查核結束後已移除三個臨時容器，原本 prod 與 staging 健康檢查仍為同一 build，握手正常，graph ready。

### 重新檢索

在新庫使用空白 `ABLATION_DIR` 執行 [collect.py](../../evaluation/experiments/2026-12-17_kg_ablation/collect.py)、`sensitivity.py`、`metrics.py`。設定、題庫 SHA-256、編碼器指紋與 run.json 完全一致。V3 154 題、GT v2 500 題、舊開發集 113 題的原始 JSONL 各自與舊檔逐位元相同。逐題比對排除未重新生成的 `*_correct`，所有檢索分數一致。

| 指標 | N | D1 | D1 減 N，百分點及 95% 區間 |
|---|---:|---:|---:|
| V3 步驟召回 | 77.16% | 80.09% | +2.92 [1.34, 4.72] |
| V3 全步驟命中 | 78/154 | 84/154 | +3.90 [0.65, 7.38] |
| GT v2 經節召回 | 80.88% | 80.10% | −0.78 [−1.39, −0.26] |
| GT v2 錨點覆蓋 | 83.57% | 82.75% | −0.82 [−1.35, −0.34] |

差值從逐題原值計算，再四捨五入。V3 依 77 個群組重抽，GT v2 依題重抽，10,000 次，種子 20261217。D1 相對 N 在 V3 有 14 題上升、2 題下降，在 GT v2 有 9 題上升、23 題下降。可重現的是這兩種方向不同的結果。

### 封存判讀與重新作答

離線執行 `bash evaluation/research.sh check` 和 `evaluation/.venv/bin/python paper/tools/december_tables.py --check` 均通過。以本機原始紀錄副本重跑走圖、親屬補強、核對與事件評分，評分檔與事件路徑吻合。論文以 pdflatex 編譯兩次，`pdftotext -layout` 擷取文字與提交的 PDF 相同。這些檢查確認既有判讀和表格的一致性。

另以新建圖譜重新抽出 G8、G12、6 題出生敘事，取樣結果與封存檔逐位元相同。使用本機 Gemma 4 E4B IT，revision `ee0ef6023621cff504d758262d4e04895a5af4a2`、溫度 0、種子 20261217，最多 10,000 個輸出 token。從研究入口重取段落、重新讀題和作答，未餵入歷史判讀。第二輪共用第一輪的讀題、卡片與程式答案，僅對生成分支再次發送相同提示，先核對段落 ID 與請求 SHA-256。

| 題組 | 封存判讀 | 本次查核判讀 | 本次分流，核對／事件／模型 |
|---|---:|---:|---:|
| V3 親屬 35 題 | 33、32 | 30、30 | 16／7／12 |
| G8 | 7、7 | 7、7 | 7／0／1 |
| G12 | 12、12 | 12、12 | 12／0／0 |
| 出生敘事 6 題 | 4/6 | 5/6 | 0／0／6 |

[逐題核對表](2026-12-18_reproduction_answers.csv)保留分流、分數、回答 SHA-256 和判讀註記。新答案由本次查核的 AI 依[論文準則](../../paper/latex/sec5_evaluation.tex)對照人物、親屬方向、子問與推理矛盾，未盲評。個別引用精確度未另行計分。出生敘事只跑一次主方案，歷史 4/6 是前版與主方案各自的成績。新答案明答亞當為父親，仍未答出瑪迦是母親。沒有新證據顯示事件規則可遷移至這六題。

- 55 題的 D1 初始段落順序及第一次讀題的請求雜湊全數相同。七題事件的程式回答及引用一致。V3 只有 B21 的分流改變，從程式核對轉為生成，未能回答基連。A16 也未取得原本的人物配對。兩題的卡片狀態均變為 `first`。這將差異定位在初始檢索之後，無法據此歸因到某一項 GPU 或模型設定。
- V3 兩輪未完整答對的題號都是 A16、A19、B18、B20、B21。第二輪 A19 沒有完整輸出，保留分母 35 並計 0 分。單獨重試同提示也到達長度上限，10,000 個 token 中有 9,999 個推理 token，無最終答案。若只計完成的題目，第二輪為 30/34。12 對有完整兩輪生成輸出的題目，沒有一對文字逐位元相同。
- A14 第二輪答對兩人為兄弟，但另稱母親帶孩子同行，經文未支持。此處認定不改變親屬推論。若此細節也計錯，第二輪為 29/35。G8 的 F02a 題幹未指定章，金標取代上 6 章的沙麥，模型採 8 章同名者，依原金標計錯。
- 本次重新生成涵蓋主方案和出生敘事。其餘消融組使用歷史輸出重算，未重新生成所有對照組。55 題是開發集，共用讀題與證據，無法從兩輪推論新家庭上的準確率。

## 三、獨立重現的障礙

1. **歷史參考檔未隨 Git 交付。** 另將文字建置的兩個對帳路徑指向空目錄，實際停在 `DiffError`，缺 `reference/bible_md/創世記.md`。這些檔案不提供新經文，但[文字層](../../ragdata/src/ragdata/stages/__init__.py)會製作差異報告，結構層另建舊 ID 對照，編碼層檢查舊向量相容性。[預設路徑](../../ragdata/src/ragdata/paths.py)固定在本機 store，`--store` 僅切換層目錄。須另提供 66 份舊 Markdown、canonical_full.jsonl、legacy_output 和核對清單，或明確區隔可獨立建置的新版與歷史對帳版。跳過對帳會改變原始版本指紋。
2. **題庫與權重需要另外取得。** 154 題的 `reports/complex_v3_20261206/final/questions_v3.json` 只在本機。舊 113 題及家譜取樣排除清單還會讀取 [complex_eval.py](../../evaluation/experiments/2026-11-03_kg_walk_eval/complex_eval.py) 指定的三份檔案。BGE-M3、reranker tokenizer、重排器與 Gemma 權重也依賴離線快取。應提供可取得的輸入清單、版本摘要和安裝方法。舊版分數的完整重審另需原始回答與多輪讀題快取。
3. **歷史實驗要分版本查核。** 由 `b2c27d9` 和 `d85c7eb` 的原始記錄核對 Round 0 至 2 的 Gemma 命中率為 95%、93%、97%。以 `d248f18` 的 backend、scripts/entity_extraction、bible_chunking、ground_truth.json 搭配現有 [replay_routes.py](../../paper/tools/replay_routes.py) 重放，三輪 Gemma 的空分類器路由各符合 100/100。直接使用 HEAD 會缺少 `utils.entity_dicts`。這些是舊紀錄與路由重放，未重建當時的抽取模型及舊資料庫。
4. **Round 3 信賴區間有一格與重算不符。** [現稿第 118 行](../../paper/latex/sec6b_round3.tex#L118)的 Original 100、Routed 減 dense、Anchor coverage@5 寫為 [5.8, 19.7]。以[封存三組資料](../../evaluation/archive/round3_2026-09/README.md)和固定種子 20260930 重抽 10,000 次，得到平均 0.120334、下界 0.063334、上界 0.183334。按稿件精度應為 **+12.0 [6.3, 18.3] 個百分點**。舊稿 `git show 0e7ac30:paper/latex/sec6b_round3.tex` 亦為 [.063, .183]。同表其他七格的差值及區間相符。原重算程式仍讀 `evaluation/results_*`，在乾淨副本會因找不到檔案而停止。下方提供不改原檔的執行方式。

## 四、查核與重跑

本機保留約 361 MiB 在 `evaluation/results_reproduction_20261218/`，受 Git 忽略。含九層、向量、契約、兩份投影報告、摘要、重新檢索和原始作答。臨時容器帳密未保留。在專案根目錄重驗本次結果可執行

```bash
O=evaluation/results_reproduction_20261218
scripts/.venv/bin/python paper/tools/check_december_rebuild.py "$O" \
  --projection "$O/verify.json" --projection "$O/serving_verify.json" \
  --retrieval "$O/fresh"
bash evaluation/research.sh check
evaluation/.venv/bin/python paper/tools/december_tables.py --check
```

`live.jsonl` 存首次 61 份輸出，`live2.jsonl` 存第二輪 12 份完整生成，未完成項見 `answers.log` 與 `retry.jsonl`。`round2_status` 的 shared 代表共享程式答案，complete 代表重新生成，incomplete 代表未完成，not_run 代表探針僅跑一次。`gt.log` 含 16 段引文的對帳細節。工具採本次主機的逐位元比對標準，其他 GPU 上的向量如有差異，應另參考 G-ENC 的數值容差。

另起一次空目錄重建時，先備妥[建置環境](../rebuild_pipeline.md)與本機參考檔。這組指令不連資料庫。

```bash
set -e
O=$(mktemp -d)
export HF_HOME=/mnt/ollama-data/huggingface HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
PYTHONPATH=ragdata/src:packages scripts/.venv/bin/python -m ragdata pipeline run \
  --date 20261103 --store "$O/layers" --releases "$O/releases" --report "$O/pipeline.json"
scripts/.venv/bin/python paper/tools/check_december_rebuild.py "$O"
```

要從新庫重跑，需把三個資料庫連線指向隔離實例。照[載入說明](../rebuild_pipeline.md)分開執行 `load --slot inactive`、`kg-project`、`verify`，明確指定新 layers、releases 與 contracts，各自只對測試環境操作。單一 `pipeline run --load` 仍讀預設 contracts 目錄。研究啟動前，僅在測試 PG 指定 staging build。另將 V3 題庫放入新 store 對應位置。研究用的 `local.sh` 會設定連線位址，隔離實例的連線變數、`RAG_STORE` 與 `CONTRACTS_ROOT` 須在 source 後覆寫。

若使用已驗證的本機 staging，以下以新目錄重新收集檢索結果及主方案答案。可在最後一行加 `--sample-only` 只重建題組。新答案須獨立判讀。

```bash
(
  set -e
  source evaluation/experiments/2026-12-17_kin_events/local.sh
  W=$(mktemp -d)
  echo "$W"
  export ABLATION_DIR="$W/retrieval"
  D=evaluation/experiments/2026-12-17_kg_ablation
  backend/.venv/bin/python "$D/collect.py"
  backend/.venv/bin/python "$D/sensitivity.py"
  evaluation/.venv/bin/python "$D/metrics.py"
  backend/.venv/bin/python paper/tools/rerun_december_answers.py "$W/answers"
)
```

本次使用臨時驅動程式呼叫原研究入口。整理出的[重跑工具](../../paper/tools/rerun_december_answers.py)另保留單題失敗狀態，避免一次不完整輸出中止整批。已核對全部 61 題抽樣，並以三題分別實測核對、事件及生成分支。資料層與共用程式在完整 Git clone 的測試為 3,103 項通過，另以本次拋棄式資料庫補跑 10 項整合測試，均通過。初次用無 .git 的匯出副本跑測試，日期查詢與空白 scripts 虛擬環境造成兩項失敗，完整 clone 及專案虛擬環境消除了這兩項環境問題。

Round 3 的歷史表格可直接指定已搬移的封存目錄重算

```bash
evaluation/.venv/bin/python - <<'PY'
from pathlib import Path
from paper.tools import round3_stats
round3_stats.EVAL_DIR = Path("evaluation/archive/round3_2026-09")
round3_stats.main()
PY
```
