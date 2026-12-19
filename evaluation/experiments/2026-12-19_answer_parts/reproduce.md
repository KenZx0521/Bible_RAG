# 版本與重算

從專案根目錄執行。對照採[第七輪完整版本](../2026-12-19_answer_verify/README.md)。本輪鎖定後端和共用套件 91 份 Python 檔、重放驅動、共用引擎、版本鏈、事前計畫和 C 組題檔。版本檢查只在暫存副本中反套 [integration.patch](integration.patch)，移除新增模組的項目後比對上輪 90 份檔案。主評估不依 C 組結果調整。

## 以版本檔和評分表重算

```bash
set -e
U=evaluation/experiments/2026-12-19_answer_parts
T=evaluation/results_answer_parts_20261219
P=backend/.venv/bin/python
V=evaluation/.venv/bin/python
export OPENBLAS_NUM_THREADS=1
python3 -B "$U/verify_parts.py"
"$V" -B "$U/parts_metrics.py"
```

結果採用[第七輪題目與分數](../2026-12-19_answer_verify/results.csv)，按題號、原答全文雜湊及匿名代號對齊。英文代碼 old、new 分別代表第七輪及第八輪。題號、零字元與全文串接後取 SHA-256 前 12 碼為匿名代號。未變動的回答沿用原判，已見原答複評不一致仍保留前一輪分數。新題同題同文只評一次。採既有群組配對重抽 10,000 次，種子 20261217。

## 從私有紀錄產生報告和檢視頁

需要歷輪 evaluation/results_*、本機 RCUV 原典及對應實驗環境。以下會重建匯出檔案。

```bash
"$V" -B "$U/parts_diagnose.py"
"$V" -B "$U/parts_metrics.py" --export
"$V" -B "$U/parts_view.py"
PYTHONPATH=/mnt/ollama-data/bible_rag_store/tools/pytest_shim "$P" -B -m pytest backend/tests -q -p no:cacheprovider
```

[checks.csv](checks.csv) 每列是一個解析到的需求。同一問句可能拆成多項，也可能只辨認出一項。系統只在所有已辨識需求都有證據且初稿至少一項未匹配時才改答。[citations.csv](citations.csv) 每列為改答項目使用的一個經節，含空白正規化後的經文雜湊。跨項可重複。逐項檢查經文在檢索內容及引用中出現，文字對應不能替代語意判讀。[coverage_C.csv](coverage_C.csv) 以同書卷中忽略標點及空白的文字比對題檔的參考經文，只作事後診斷。

## 從本機重跑查詢

依賴[第七輪環境](../2026-12-19_answer_verify/reproduce.md)、551 份 candidate 與快取。沿用 staging 建置 b20261218_cea0f690、BGE-M3、重排器、Gemma 4 E4B IT、PostgreSQL、Neo4j、RCUV。兩組的 top_k 為 5，融合參數為 0.3。沿用歷輪圖譜、關鍵詞槽、證據模式、親屬核對與驗證。兩組皆開啟 use_answer_verify，實驗組多開 use_answer_parts。

在獨立工作副本中使用新的空輸出目錄。使用原始快取重用請求類型和完整參數相同的模型回覆。既有題檔會跳過，版本不符時會停止。dev 重跑實驗組，freeze 在新題進入 candidate 之前完成，holdout 重跑兩組。若新生成的內容不同，應另行匿名評閱。

```bash
mkdir -p "$T/cache"
cp --update=none evaluation/results_answer_verify_20261219/cache/*.json "$T/cache/"
(
  source evaluation/experiments/2026-12-19_grounding/env.sh
  "$P" -B "$U/parts_run.py" dev
  "$P" -B "$U/parts_run.py" freeze
  "$P" -B "$U/parts_run.py" holdout
)
python3 -B "$U/parts_review.py" dev
python3 -B "$U/parts_review.py" C
```
