# 第十輪版本核對與重算

從專案根目錄執行。參考[第九輪重算說明](../2026-12-19_answer_roles/reproduce.md)取得先前評分表與本機環境的背景。

## 只核對版本及統計

```bash
set -e
D=evaluation/experiments/2026-12-20_semantic_plan
E=evaluation/results_semantic_plan_20261220
P=backend/.venv/bin/python
V=evaluation/.venv/bin/python
export OPENBLAS_NUM_THREADS=1
python3 -B "$D/verify_plan.py"
"$V" -B "$D/plan_metrics.py"
"$V" -B "$D/consistency.py"
```

[版本紀錄](freeze.json)的 SHA-256 為 `b99e7af1a1df8c52de14c5d3626f954df2f3394024938570d6d450f387f8f40f`。核對程式檢查 93 個後端與共用檔、題檔、計畫、驅動、引擎和上輪版本鏈。它只在暫存副本反套 [integration.patch](integration.patch)，排除新增的解析模組後比對第九輪的 92 個檔案。

[統計程式](plan_metrics.py)從 [1,370 列對照資料](results.csv)核對舊版同文的原評、匿名評分、題組歸屬、證據筆數、逐項狀態與覆蓋紀錄，要求重算與 [report.json](report.json) 相同。`old` 代表第九輪，`new` 代表開啟 `use_semantic_plan` 的第十輪。`right` 表示全題答對，`supported` 表示 1S。`calls` 包含快取命中。`called` 只計額外解析。配對重抽沿用 10,000 次、種子 20261217 和百分位區間。MZ 與 M 共用題群但分開統計。[重述核對程式](consistency.py)將 [語意盲評](intent_review.md)對應到實際觸發的解析，輸出 [consistency.csv](consistency.csv)。空白表示該側未呼叫或無法成對比較。

## 從本機原始紀錄重建

```bash
"$V" -B "$D/plan_diagnose.py"
"$V" -B "$D/plan_metrics.py" --export
"$V" -B "$D/consistency.py"
"$V" -B "$D/plan_view.py"
(
  source evaluation/experiments/2026-12-19_grounding/env.sh
  "$P" -B "$D/direction_probe.py"
)
PYTHONPATH=/mnt/ollama-data/bible_rag_store/tools/pytest_shim "$P" -B -m pytest backend/tests -q -p no:cacheprovider
```

需備有本機 RCUV、路由詞典與歷輪 `evaluation/results_*` 紀錄。逐筆核對兩版來源、上游決策與模型請求序列。模型快取鍵為類型及完整參數序列化後的 SHA-256。匿名代號取題號、零字元與回答全文的 SHA-256 前 12 碼。改答須逐項能在取回內容與最終節引中追溯。診斷程式另產生只含問題及提案的 [readings.json](../../results_semantic_plan_20261220/readings.json)。[逐題比較頁](../../results_semantic_plan_20261220/review.html)保留完整回答與節引，限本機研究使用。

[方向檢查](direction_probe.py)是評分後的獨立診斷。從留存的上下文還原經文標記，使用本機快取的提案代替模型，再核對是否能重現正式紀錄。只在成對提案均為稱謂，一對一錯且兩人恰好顛倒時，將判對一側的主體與對象帶入另一側的提案。另直接測試底層稱謂規則能否取得證據。未另行檢索、呼叫模型、變更後端或覆寫主評估。

## 從查詢端重放

請在獨立工作副本使用空白的本輪輸出目錄。需具備第九輪 637 題的完整回答和快取，以及上一節所列歷輪紀錄。以本機 staging 版本 `b20261218_cea0f690`、PostgreSQL、Neo4j、BGE-M3、重排器和 Gemma 4 E4B IT 執行。引擎檢查模型版本、向量及重排器指紋。兩版皆用 top_k 5、融合權重 0.3、相同圖譜策略、關鍵詞槽、證據模式及先前的生成後驗證。

```bash
mkdir -p "$E/cache"
cp --update=none evaluation/results_answer_roles_20261219/cache/*.json "$E/cache/"
(
  source evaluation/experiments/2026-12-19_grounding/env.sh
  "$P" -B "$D/plan_run.py" dev
  python3 -B "$D/plan_review.py" dev
  "$P" -B "$D/plan_run.py" freeze
  "$P" -B "$D/plan_run.py" holdout
  python3 -B "$D/plan_review.py" fresh
)
```

開發集基準沿用第九輪紀錄。開發期間先跑了一次試作，額外解析 189 次。之後調整規則並重跑，主表使用定稿的 186 次。試作與定稿僅在完整請求相同時共用模型快取。M 及 MZ 共 48 個問法則在凍結後依序跑基準與實驗組。重放時會略過已存在的輸出，版本雜湊改變時須停止。要重建同一批回答，可在空白工作副本帶入完整本輪快取。若重新生成的答案或提案不同，需另存版本並重新匿名評閱，再輸出對應評分表。
