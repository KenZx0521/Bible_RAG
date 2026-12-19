# 第六輪版本與重算

從專案根目錄執行。[程式版本核對](verify_bridge.py)比對本輪 89 份與[上輪](../2026-12-19_kin_extract/freeze.json) 88 份 Python 檔雜湊。只在暫存目錄反套 [integration.patch](integration.patch) 還原四份修改過的檔案，新增的 kin_bridge.py 另列在本輪 [freeze.json](freeze.json)。統計用 NumPy，按問題群組重抽 10,000 次，種子為 20261217。

## 只用評分表與版本檔核對

```bash
set -e
Y=evaluation/experiments/2026-12-19_kin_bridge
W=evaluation/results_kin_bridge_20261219
V=evaluation/.venv/bin/python
P=backend/.venv/bin/python
export OPENBLAS_NUM_THREADS=1
python3 -B "$Y/verify_bridge.py"
"$V" -B "$Y/bridge_metrics.py"
"$V" -B "$Y/program_metrics.py"
```

## 使用工作區內的原始紀錄

使用歷輪 evaluation/results_* 與本機 RCUV。以下命令從私有回答、模型快取及匿名判讀重建公開統計與本機檢視頁。依序執行，可在不啟動模型服務時檢查 503 題。

```bash
"$V" -B "$Y/bridge_diagnose.py"
"$V" -B "$Y/bridge_metrics.py" --export
"$V" -B "$Y/program_metrics.py" --export
"$V" -B "$Y/bridge_view.py"
PYTHONPATH=/mnt/ollama-data/bible_rag_store/tools/pytest_shim "$P" -B -m pytest backend/tests -q -p no:cacheprovider
```

[結果表](results.csv)每題各一列 old、new，評分以題號和回答全文的雜湊核對。開發題的舊答沿用第五輪，其他依本輪 [開發題](grade_dev.md) 和 [B 題](grade_B.md) 匿名審查。錯引、無節引分別為 E 與 N。多節共同支持的關係在 [citations.csv](citations.csv) 保留全部經文單元，只在最後一筆計一次關係數。[coverage_B.csv](coverage_B.csv) 在同書卷來源文字刪除標點和空白後，核對各題參考單元是否出現。只供診斷，不參與推論。

## 本機完整重放

需要[既有環境](../2026-12-19_kin_extract/reproduce.md)與第五輪 candidate 的 467 份回答。本輪仍使用 staging b20261218_cea0f690、RCUV、BGE-M3、重排器、PostgreSQL、Neo4j 與 Gemma 4 E4B IT。top_k 5、融合 0.3，兩臂皆開 graph、event_registry、graph_walk、kin_card、kin_read、關鍵詞槽、R3 證據與第五輪以前的親屬核對。實驗組多開 use_kin_bridge，優先於 use_kin_extract。補充讀取使用結構化 JSON，停用 thinking，輸出上限 384 tokens。

在獨立工作副本使用空的本輪輸出目錄。已存在的題目會跳過，快取只重用請求類型與完整參數相同的結果。實驗原始輸出保留在本機。dev 只重跑處理組，freeze 在新題尚未寫入 candidate 前執行。holdout 才讀取新題，先基準後處理組。兩臂只收到問題與正常取回的經文，無題號、參考答案、分群或分數。若重跑後回答變動，須另外匿名審查。

```bash
mkdir -p "$W/cache"
cp --update=none evaluation/results_kin_extract_20261219/cache/*.json "$W/cache/"
(
  source evaluation/experiments/2026-12-19_grounding/env.sh
  "$P" -B "$Y/bridge_run.py" dev
  "$P" -B "$Y/bridge_run.py" freeze
  "$P" -B "$Y/bridge_run.py" holdout
  "$P" -B "$Y/direct_only.py"
)
python3 -B "$Y/bridge_review.py" dev
python3 -B "$Y/bridge_review.py" B
```

[direct_only.py](direct_only.py) 是開封後的消融檢查。在獨立查詢程序中只替換新增的補充讀取，使其不呼叫模型並返回無證據。保留所有既有讀取及最終生成。逐題重跑 API 邏輯，核對來源、證明、答案和扣除該讀取後的完整呼叫序列。每題的答案均與主實驗某一側逐字相同，依相同答案雜湊沿用評分。此模式僅供實驗，未新增服務端設定。
