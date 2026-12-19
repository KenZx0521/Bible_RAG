# 第五輪實驗重算

以下指令在儲存庫根目錄執行。重算統計只需既有的前輪腳本和評分檔、Python、NumPy 與 patch。核對程式以暫存副本反套 [integration.patch](integration.patch)，檢查本輪 88 份與第四輪 87 份 Python 原始檔的 SHA-256。此差異只包含五份既有檔案的變動，新增的 kin_extract.py 單獨列於版本檔。

```bash
set -e
H=evaluation/experiments/2026-12-19_kin_extract
M=evaluation/results_kin_extract_20261219
V=evaluation/.venv/bin/python
P=backend/.venv/bin/python
export OPENBLAS_NUM_THREADS=1
python3 -B "$H/verify_extract.py"
"$V" -B "$H/extract_metrics.py"
```

統計從 [results.csv](results.csv) 與匿名前後評分重新計算，對照 [report.json](report.json)。沿用前輪 score.py 的群組配對重抽，亂數種子 20261217，10,000 次。同步檢查引文、抽取紀錄、Q 診斷與事後對照的題號及欄位。後端測試使用本機既有 pytest 環境。

```bash
PYTHONPATH=/mnt/ollama-data/bible_rag_store/tools/pytest_shim "$P" -B -m pytest backend/tests -q -p no:cacheprovider
```

## 用本機完整作答重建檔案

需保留歷次 evaluation/results_*、RCUV 原文與本機的路由詞典。下列命令會重建相應診斷、評分及檢視頁。檢視頁以文字方式顯示模型輸入與輸出，不需啟動伺服器。

```bash
(
  source evaluation/experiments/2026-12-19_grounding/env.sh
  "$P" -B "$H/extract_diagnose.py"
  "$P" -B "$H/reader_probe.py"
)
"$V" -B "$H/extract_metrics.py" --export
"$V" -B "$H/extract_view.py"
```

[reference_paths.csv](reference_paths.csv) 在開封後才建立，用於關係覆蓋診斷。subjects 按題目所問的人物順序列名。branches 的每段以 > 表示家長至子女方向，以 | 分隔分支。coverage_Q.csv 只在同書卷來源比對去掉標點空白的參考文字。不同單元即使是同一個名字，也未必是同一人，欄位 complete 只反映必要親子對齊全。reader_probe.py 只重建有呼叫結構化讀取的題目，使用保存的逐題來源和原始模型輸入核對，再以唯一最短路徑取代提案。這兩支腳本都不會送出模型請求。

## 從查詢重新執行

本輪使用本機 staging `b20261218_cea0f690`、RCUV、BGE-M3、重排器、PostgreSQL、Neo4j 與 Gemma 4 E4B IT。沿用[第四輪環境](../2026-12-19_kin_paths/reproduce.md)及模型快取。top_k 5、融合 0.3，啟用 graph、event_registry、graph_walk、kin_card、kin_read、關鍵詞槽、R3 證據及前輪核對。新讀取使用 JSON schema，關閉 thinking，上限 512 tokens。版本檔記錄後端、[共用引擎](../2026-12-19_grounding/run.py)、[本輪驅動](extract_run.py)、計畫、題檔與前一版鎖定檔的雜湊。題目交給 API 時沒有編號、標籤、參考答案或評分。

請在獨立工作副本中重放，使用空的本輪輸出目錄。原始資料已保存在本機，重跑同一資料夾會跳過現有回答。dev 的對照採第四輪 series/final 保存的 431 份結果。freeze 僅讀取新題檔的雜湊，在開發題完成且尚未混入 Q 之前執行。holdout 依序執行關閉與開啟抽取的完整 API 邏輯，共用引擎僅重用請求種類、提示、參數全相同的快取。

```bash
mkdir -p "$M/cache"
cp --update=none evaluation/results_kin_paths_20261219/series/cache/*.json "$M/cache/"
(
  source evaluation/experiments/2026-12-19_grounding/env.sh
  "$P" -B "$H/extract_run.py" dev
  "$P" -B "$H/extract_run.py" freeze
  "$P" -B "$H/extract_run.py" holdout
)
python3 -B "$H/extract_review.py" dev
python3 -B "$H/extract_review.py" Q
```

評分用題包先按題與回答全文的雜湊去重，再打亂順序。若重放的回答不同，需要重新匿名審閱，用新代號取得評分後才能匯出。原始回答與模型快取留在本機，無需上傳。
