# 2026-12-17 自動親屬問答

[實驗紀錄](../../../docs/records/2026-12-17_kin_auto.md) ｜ [事前設計](design.md) ｜ [出新題時的檔案雜湊](frozen.json)

## 重算已保存的結果

從專案根目錄執行，只需要 Python 標準函式庫。程式核對凍結版本、178 個提示和評分的對應，再由逐題表重算答對數與勝負。路由部分顯示已保存的摘要。

```bash
python3 evaluation/experiments/2026-12-17_kin_auto/summarize.py
```

- [scores.csv](scores.csv) 和 [summary.json](summary.json) 是主試驗。每個 arm 欄的 1 代表完整答對。plain 是 D1 無卡，original 是新解題程式搭原圖，quotes、rows、full 依序使用補強圖取回原文、附關係列、再附推導。無卡時重用 plain。tokens 只計回答提示。group 沿用[走圖實驗](../2026-12-17_kg_ablation/scores.csv)的群集，新題則按家譜分組。
- [extra_scores.csv](extra_scores.csv) 為事後對照。G 和 G2 是封存兩次卡片重放，original_auto 和 full_auto 再用明文推斷人物性別。表內 original、full 的分數沿用主試驗，這張表的 ids、status 和 terms 指套用自動規則後的結果。新題無封存對照，相關欄留空。
- 各組 key 為提示雜湊前 12 碼，完整 SHA-256 與評分見[主試驗](judgments.tsv)、[自動方向](direction_judgments.tsv)、[舊卡重放](replay_judgments.tsv)。雜湊分別對請求的排序 JSON 和修正引用後的回答 UTF-8 計算。原始回答、讀題輸出、含全文的卡片只留本機。
- [overlay.txt](overlay.txt) 是僅在記憶體套用的人工修訂。P 為親代指向子代，B 為手足，S 為配偶。F 和 M 分別標記男性、女性。link 整合人物，move 轉移部分經節，retarget 和 retail 分別轉移親代和子代。程式檢查經節存在、關係端點、重複邊與親子循環，無法保證每條關係的語意正確。
- [新題](fresh_questions.json)與[依據](fresh_truth.json)依 F01 至 F04 配對。names 依序為上一代、祖父、父、孫，units 依序支持三個親子關係。
- [routing.json](routing.json) 中 read 和 narrow 是寬、窄規則觸發數。gate、strict 都在 D1 與 D0 間切換，selective 在 D1 與 N 間切換。y 為 gate 的全步命中率或一般題錨點涵蓋。mean 是比例，pp 與區間用百分點。

## 本機重新收集

需有[前輪設定](../2026-12-17_kg_ablation/README.md)對應的環境及本機原始結果，包括 run.json 與 v3.jsonl。重放舊卡另需 store 下的 complex_v3_20261206/run_r15c6。使用本機 staging、相同指紋的編碼器及 8010 的 Gemma。收集新題需要 GPU。以下從根目錄執行。

```bash
D=evaluation/experiments/2026-12-17_kin_auto
export ABLATION_DIR=evaluation/results_kg_ablation_20261217
export AUTO_DIR="evaluation/results_kin_auto_$(date +%Y%m%d_%H%M%S)"
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH=packages:backend:evaluation:ragdata/src:evaluation/experiments/2026-12-17_kg_ablation
export RAG_ENV=staging RAG_BUILD_ID=b20261103_615c1ceb RAG_KEYWORD_SLOT=true
export CONTRACTS_ROOT=/mnt/ollama-data/bible_rag_store/contracts
export NEO4J_URI=bolt://127.0.0.1:7687 POSTGRES_HOST=127.0.0.1 QDRANT_HOST=127.0.0.1
export HF_HOME=/mnt/ollama-data/huggingface HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
export HF_HUB_DISABLE_PROGRESS_BARS=1 TOKENIZERS_PARALLELISM=false
P=backend/.venv/bin/python
"$P" "$D/family.py"
"$P" "$D/reader.py" v3
"$P" "$D/batch.py" v3 --baseline
"$P" "$D/solve.py" v3
"$P" "$D/batch.py" v3
evaluation/.venv/bin/python "$D/fresh.py"
"$P" "$D/collect_fresh.py"
"$P" "$D/reader.py" fresh
"$P" "$D/solve.py" fresh
"$P" "$D/batch.py" fresh
"$P" "$D/routing.py"
"$P" "$D/direction.py"
"$P" "$D/replay.py"
```

只在新目錄先執行一次 `--baseline`。若中斷後已有五組映射，續跑時直接用完整的 `batch.py v3`。讀題與生成使用快取，同請求只取一份回答。新生成若與舊紀錄不符，須另行判讀，無法直接套用先前的評分。

## 核對本機原始紀錄

沿用上面的環境變數。下列指令不呼叫模型，會在原始結果目錄重新輸出分數。

```bash
export AUTO_DIR=evaluation/results_kin_auto_20261217
"$P" "$D/test_experiment.py"
"$P" "$D/verify.py"
"$P" "$D/check_extra.py"
"$P" "$D/routing.py"
for f in scores.csv extra_scores.csv summary.json routing.json frozen.json fresh_questions.json fresh_truth.json
do
  cmp "$D/$f" "$AUTO_DIR/$f" || exit 1
done
```
