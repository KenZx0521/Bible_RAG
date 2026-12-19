# 版本與重算方式

從專案根目錄執行。實驗於 12 月 19 日開始，12 月 20 日完成。程式以本機 staging 為準。[第八輪](../2026-12-19_answer_parts/reproduce.md)提供先前版本、相同模型與快取的細節。

## 從評分表核算

```bash
set -e
A=evaluation/experiments/2026-12-19_answer_roles
B=evaluation/results_answer_roles_20261219
P=backend/.venv/bin/python
V=evaluation/.venv/bin/python
export OPENBLAS_NUM_THREADS=1
python3 -B "$A/verify_roles.py"
"$V" -B "$A/roles_metrics.py"
```

版本核對檢查本輪 92 份後端及共用檔案、計畫、驅動、共用引擎、題檔與版本鏈。只在暫存副本反套 [integration.patch](integration.patch)，移除本輪新增模組後核對第八輪 91 份檔案。統計程式核對匿名代號、舊版回答雜湊和原判、證據筆數、分項紀錄與取回經文統計，重算結果須與 [report.json](report.json) 一致。old 代表第八輪，new 代表開啟 use_answer_roles 的第九輪。同題同文只評一次。新題 K 與追加 L 分開統計。L 的 source 欄對應開發集原題。

## 從私有原始紀錄重建

```bash
"$V" -B "$A/roles_diagnose.py"
"$V" -B "$A/roles_metrics.py" --export
"$V" -B "$A/roles_view.py"
PYTHONPATH=/mnt/ollama-data/bible_rag_store/tools/pytest_shim "$P" -B -m pytest backend/tests -q -p no:cacheprovider
```

以上需要本機 RCUV 和歷輪 evaluation/results_*。每筆模型呼叫按類型與完整參數計算 SHA-256，用以查找快取及比對請求序列。匿名代號採題號、零字元和回答全文合併後 SHA-256 前 12 碼。題號和答案鍵僅供對齊、評分。改答逐項確認證據單元在原有來源及最終節引內，人工或 AI 另評語意。

## 從查詢端重放

在獨立工作副本使用空白輸出目錄。需備齊上輪 587 份實驗回答與快取、BGE-M3、重排器、PostgreSQL、Neo4j、Gemma 4 E4B IT、RCUV 和 staging 建置 b20261218_cea0f690。兩版 top_k 為 5，融合權重為 0.3，圖譜、關鍵詞槽、證據模式、既有親屬和生成後驗證均相同。若只重算同一批輸出，使用完整本輪快取。若重新生成的內容不同，需重新匿名評閱。

```bash
mkdir -p "$B/cache"
cp --update=none evaluation/results_answer_parts_20261219/cache/*.json "$B/cache/"
(
  source evaluation/experiments/2026-12-19_grounding/env.sh
  "$P" -B "$A/roles_run.py" dev
  python3 -B "$A/roles_review.py" dev
  "$P" -B "$A/roles_run.py" freeze
  "$P" -B "$A/roles_run.py" holdout
  python3 -B "$A/roles_review.py" K
  "$P" -B "$A/rephrase_run.py" freeze
  "$P" -B "$A/rephrase_run.py" run
  python3 -B "$A/roles_review.py" L
)
```

開發集基準沿用第八輪完整紀錄。K、L 均先跑基準，再重跑實驗組。重放會跳過已存在的題檔，版本雜湊變動時應停止。追加診斷的初次檢查遇到改寫檔仍在編修，系統在查詢前即停止。確認尚未產生任何 L 組輸出並保留初始紀錄後，以定稿重新鎖定。見[追加計畫](rephrase_plan.md)及[版本紀錄](rephrase_lock.json)。
