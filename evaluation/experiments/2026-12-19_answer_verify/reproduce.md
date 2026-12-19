# 第七輪實驗重算

從專案根目錄執行。[主試驗鎖檔](freeze.json)固定後端與共用套件 90 份 Python 檔、主試驗驅動、上一版鎖檔、共用引擎、計畫和 A 題檔。另用[追加鎖檔](transfer_lock.json)固定主試驗、D 題檔、計畫及追加驅動。版本檢查僅在暫存目錄中反套 [integration.patch](integration.patch)，排除新增模組後核對第六輪全部 89 份檔案。

## 使用版本檔和評分表重算

```bash
set -e
Z=evaluation/experiments/2026-12-19_answer_verify
R=evaluation/results_answer_verify_20261219
V=evaluation/.venv/bin/python
P=backend/.venv/bin/python
export OPENBLAS_NUM_THREADS=1
python3 -B "$Z/verify_answer.py"
"$V" -B "$Z/verify_metrics.py"
"$V" -B "$Z/program_metrics.py"
```

## 從本機原始紀錄重建

使用歷輪 evaluation/results_* 下的私有回答、請求快取與本機 RCUV。依序核對來源、原答、經文、判讀代號和額外呼叫，再重建檢視頁。若需要保留現有匯出資料，先在獨立副本執行。

```bash
"$V" -B "$Z/verify_diagnose.py"
"$V" -B "$Z/verify_metrics.py" --export
"$V" -B "$Z/program_metrics.py" --export
"$V" -B "$Z/verify_view.py"
PYTHONPATH=/mnt/ollama-data/bible_rag_store/tools/pytest_shim "$P" -B -m pytest backend/tests -q -p no:cacheprovider
```

[results.csv](results.csv) 每題各一列 old 和 new。代號為題號加空字元及完整回答的 SHA-256 前十二碼。開發集原答沿用第六輪判定，題目與回答雜湊不變才複用。其餘取本次匿名判定。S 表示有可定位節引支持對應事實且未查到錯引，無需逐一涵蓋每個推論。E 表示有錯引，N 表示沒有可定位節引。引用和整題正確分開判定。1S 同時符合兩項，不能解讀為逐句均有證明。

[核對紀錄](citations.csv) 每次使用的經文單元各一行，兩個子問共用同一節會列兩次。原文雜湊在合併空白後計算。檢查改答所用單元是否出現在來源和輸出節引，無法自動判定語意蘊涵。[A](coverage_A.csv) 與 [D](coverage_D.csv) 比對相同書卷內的參考文字，忽略標點與空白，只用於事後診斷。

## 本機完整重放

依賴[第六輪環境](../2026-12-19_kin_bridge/reproduce.md)、503 份既有 candidate 回答及相同快取。staging 建置 b20261218_cea0f690，使用 RCUV、BGE-M3、重排器、PostgreSQL、Neo4j、Gemma 4 E4B IT。top_k 為 5，融合參數為 0.3。沿用圖譜、關鍵詞槽、R3 證據、親屬路徑與補證設定，主試驗只切換 use_answer_verify。額外模型以結構化 JSON 回傳，停用 thinking，溫度 0，上限 320 tokens。

在獨立副本的空輸出目錄執行。相同請求類型與參數可重用快取，既有結果會跳過或因鎖檔不符停止。dev 只重跑實驗組。freeze 在新題進入 candidate 前執行。新題兩組都跑，先基準後驗證。模型只收到查詢流程的資料，不含題號、參考答案、分群與評分。若重新生成的答案有改動，應重新送交匿名評閱。

```bash
mkdir -p "$R/cache"
cp --update=none evaluation/results_kin_bridge_20261219/cache/*.json "$R/cache/"
(
  source evaluation/experiments/2026-12-19_grounding/env.sh
  "$P" -B "$Z/verify_run.py" dev
  "$P" -B "$Z/verify_run.py" freeze
  "$P" -B "$Z/verify_run.py" holdout
  "$P" -B "$Z/transfer_run.py" freeze
  "$P" -B "$Z/transfer_run.py" transfer
  "$P" -B "$Z/program_only.py"
)
python3 -B "$Z/verify_review.py" dev
python3 -B "$Z/verify_review.py" A
python3 -B "$Z/verify_review.py" D
```

消融重放只在獨立程序停用補答步驟，逐題驗證回答雜湊與來源次序，並檢查移除的呼叫恰好是最後一筆額外呼叫。統計沿用群組重抽 10,000 次，種子 20261217。
