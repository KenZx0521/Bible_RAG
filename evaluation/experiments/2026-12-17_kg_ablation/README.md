# 2026-12-17 走圖消融與親屬診斷

見[原定計畫](design.md)與[實驗結果](../../../docs/records/2026-12-17_kg_ablation.md)。以下從專案根目錄執行。

## 只看這次結果

```bash
D=evaluation/experiments/2026-12-17_kg_ablation
evaluation/.venv/bin/python "$D/summarize.py"
```

只需 NumPy 和 [scores.csv](scores.csv)。表中 x 是 V3、舊開發集的平均步驟召回或 GT v2 的經節召回，y 是全步驟命中或錨點涵蓋。H 是事後模擬，若 L 有候選就用 L0，否則用 A0。`_correct` 空白代表沒評，0 代表未完整答對。各組平均值是比例，差和區間以百分點表示。配對按列計算，V3 重抽整群再按題加權。舊開發集只提供描述統計。

[kin.tsv](kin.tsv) 列出 [kin_patterns.txt](kin_patterns.txt) 的比對結果。每個欄位依原式首次出現的人物排序，證據依關係順序。`>` 是親代指向子代，`~` 是手足邊或共用一個親代，`=` 是婚姻，`/` 是參考答案給的別名，`:1` 和 `:2` 要求同名異人。每條關係必須有出處。多解取衝突標記最少再依 ID 排序的第一解，完整命中不保證人物正確。試驗採該組 Person ID 與人工指定的路徑方向，保留圖上性別不明的限制。

[kin_scores.csv](kin_scores.csv) 對應 [kin_judgments.tsv](kin_judgments.tsv) 的每份親屬答案。一般生成的逐份評分見 [judgments.tsv](judgments.tsv)。雜湊為生成請求的排序 JSON 與修正引用後的回答 UTF-8 各自的 SHA-256。每個請求只採一份輸出。

## 重新收集

需與 [run.json](run.json) 相同的資料與模型、可讀取的本機 staging 資料庫、該版本的 backend 和 evaluation 虛擬環境。一般題與複雜題原始資料位置沿用專案 loader。另需本機 8010 的 Gemma 服務才可生成。指定新的輸出目錄避免混用前次快取。

```bash
D=evaluation/experiments/2026-12-17_kg_ablation
export ABLATION_DIR="evaluation/results_kg_ablation_$(date +%Y%m%d_%H%M%S)"
export PYTHONPATH=packages:backend:evaluation PYTHONDONTWRITEBYTECODE=1
export RAG_ENV=staging RAG_BUILD_ID=b20261103_615c1ceb RAG_KEYWORD_SLOT=true
export CONTRACTS_ROOT=/mnt/ollama-data/bible_rag_store/contracts
export NEO4J_URI=bolt://127.0.0.1:7687 POSTGRES_HOST=127.0.0.1 QDRANT_HOST=127.0.0.1
export HF_HOME=/mnt/ollama-data/huggingface HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export HF_HUB_DISABLE_PROGRESS_BARS=1 TOKENIZERS_PARALLELISM=false
backend/.venv/bin/python "$D/collect.py"
backend/.venv/bin/python "$D/sensitivity.py"
evaluation/.venv/bin/python "$D/metrics.py"
backend/.venv/bin/python "$D/generate.py" --extend --rounds
python3 "$D/kin_check.py" > "$ABLATION_DIR/kin.tsv"
backend/.venv/bin/python "$D/kin_pilot.py"
```

只需選出生成題時可用 `metrics.py --select`，不需舊開發集。原始實驗先跑無參數生成，再依序擴為 `--extend`、`--extend --rounds`。親屬實驗先跑前三組，再補原文三組。上述指令合併批次，提示相同但批次、數值精度及生成結果可能變動。收集腳本共用初始候選，不能用本次耗時推估單一策略線上延遲。

## 核對本次原始紀錄

保留本機原始目錄 `evaluation/results_kg_ablation_20261217`。以下在上述環境指向該目錄時重算，會更新該目錄內的摘要。兩個判分腳本會檢查提示與回答雜湊。新生成若有差異，須重新評分，不可套用舊分數。

```bash
export ABLATION_DIR=evaluation/results_kg_ablation_20261217
evaluation/.venv/bin/python "$D/metrics.py" --answers --archives
python3 "$D/verify_pilot.py"
cmp "$D/scores.csv" "$ABLATION_DIR/scores.csv"
cmp "$D/kin_scores.csv" "$ABLATION_DIR/pilot/scores.csv"
```

`--archives` 讀取 store 下 `reports/complex_v3_20261206/run_r15c6` 及 `reports/m2_m3_r15_20261214/G`，不影響本次實驗分數。
