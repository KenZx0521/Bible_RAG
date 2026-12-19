# 重算及實驗版本

在儲存庫根目錄執行。以下核對不需要模型服務，統計使用前幾輪共用的 NumPy 配對群組重抽函式。兩份指標程式由 CSV 及匿名審查重新計算並比對保存的 JSON。版本檢查只在暫存副本反套變更。

```bash
set -e
G=evaluation/experiments/2026-12-19_kin_paths
V=evaluation/.venv/bin/python
export OPENBLAS_NUM_THREADS=1
python3 -B "$G/verify_paths.py"
"$V" -B "$G/path_metrics.py"
"$V" -B "$G/series_metrics.py"
PYTHONPATH=/mnt/ollama-data/bible_rag_store/tools/pytest_shim backend/.venv/bin/python -B -m pytest backend/tests -q -p no:cacheprovider
```

## 從本機完整回答重建

需原有的 `evaluation/results_*`、原典與歷次評分檔。首版和第二版各自保存原始結果。末次修正只有一筆引文改變，評分與第二版相同。最終 CSV 含修正後雜湊，檢視頁可切換基準、首版、第二版及末次修正。節引由程式按經卷與節數擷取，簡寫可能漏讀。

```bash
"$V" -B "$G/path_metrics.py" --export
"$V" -B "$G/series_metrics.py" --export
"$V" -B "$G/final_audit.py"
"$V" -B "$G/path_view.py"
```

## 查詢重放

使用本機 staging `b20261218_cea0f690`、RCUV、BGE-M3、重排器、Neo4j、PostgreSQL 和 Gemma 4 E4B IT。沿用[前輪環境及生成參數](../2026-12-19_semantic/reproduce.md)。兩臂均開啟 graph、event_registry、graph_walk、kin_card、kin_read、關鍵詞槽和 R3 證據，top_k 5，融合 0.3，保留前三輪核對。處理組另啟用 `use_kin_paths`。實驗中的模型選擇採本機 JSON、關閉 thinking、上限 80 tokens。儲存每題完整回應及請求快取，評分與參考答案在查詢外處理。

重放各版本須使用分開的工作副本和輸出目錄。現存回應會被跳過，已鎖定的結果不可混入新版本。由目前程式還原時，依下列順序在副本中用 `patch -R -p1` 反套各差異，並將當版尚不存在的模組移出副本。各版程式雜湊由 [verify_paths.py](verify_paths.py) 核對。

| 版本 | 相對於後一版的還原方法 | 執行時序 |
|---|---|---|
| [末次核對](final_lock.json) | 目前程式 | final_run.py 全部 431 題 |
| [第二版](series_lock.json) | 反套 [audit.patch](audit.patch) | series_replay.py 依序 dev、freeze、transfer |
| [首版](freeze.json) | 再反套 [series.patch](series.patch)，移出 kin_series.py | replay_paths.py 依序 dev、freeze、holdout |
| [第三輪基準](../2026-12-19_semantic/final_lock.json) | 再反套 [integration.patch](integration.patch)，移出 kin_paths.py | replay_paths.py refresh 重跑 S，其他 323 題取第三輪 final |

若由基準向後重放，先載入 `source evaluation/experiments/2026-12-19_grounding/env.sh`，使用 `backend/.venv/bin/python -B`。首版 `evaluation/results_kin_paths_20261219/cache` 先沿用 semantic 的 JSON 快取，第二版在該輸出目錄的 series/cache 沿用首版快取。兩次 freeze 都在開題前執行，僅讀取題檔摘要。N 用首版程式切換開關，J 用第二版程式切換開關，基準側開關皆關閉。開發題比較不另抽生成樣本。

匿名題包由 path_review.py 的 dev、N 與 series_review.py 的 changed、J 產生。完整回答不同時按題號與全文 SHA-256 前 12 碼編號。重放若出現不同回答需另行評分。path_diagnose.py N 及 J 在相應版本用已保存來源重建文字覆蓋。distance_probe.py 在第二版和末次修正版本各產生一次元件診斷。這些程式不供後端讀取。
