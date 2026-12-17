# 經文與王朝表自動補強

[研究紀錄](../../../docs/records/2026-12-17_kin_evidence.md) ｜ [設計](design.md) ｜ [第一輪逐題](scores.csv) ｜ [重跑逐題](repeat_scores.csv)

## 不啟動模型也能重算

從專案根目錄執行，使用標準函式庫核對提示與評分對應，依題計數。

```bash
python3 evaluation/experiments/2026-12-17_kin_evidence/summary.py
```

分數欄 1 代表完整答對。plain 為 D1 無卡，original 為原圖加上輪解題器，typed 回復角色方向並在指定父母角色不明時只附原文，quotes 為自動補強圖只附原文，full 在同一批原文上加關係列及可推導的稱謂。plain2 和 full2 是追加的相同請求重跑。兩輪各自在無卡時共用同一份回答。

[首輪判讀](judgments.tsv)含 56 份新回答，其餘沿用[上輪](../2026-12-17_kin_auto/)相同提示的快取和判讀。[第二輪判讀](repeat_judgments.tsv)含 88 份回答。表格 key 為 SHA-256 前 12 碼。完整請求和回答雜湊在判讀表。原始生成和經文只留本機。[圖修訂](changes.json)列出規則、人物、原始 ID 與經節，[結構檢查](structural.tsv)沿用先前依答案整理的具名關係模式，不參與生成。

## 實際查一題

需本機 staging 資料庫、build b20261103_615c1ceb、專案 backend 虛擬環境、原始文字與圖層、相同的向量和重排模型、本機 8010 的指定 Gemma。local.sh 僅設定當前 shell 變數。ask.py 在獨立程序使用既有 D1 實驗檢索器和新圖，輸出一題一行 JSON，可一次帶多題。這個實驗檢索器也會算其他候選策略，不適合拿來估算上線延遲。

```bash
D=evaluation/experiments/2026-12-17_kin_evidence
source "$D/local.sh"
P=backend/.venv/bin/python
"$P" "$D/ask.py" '以色列王拿答的祖母叫甚麼名字？經文說她是甚麼身分？'
"$P" "$D/ask.py" --evidence-only '猶大王亞哈斯的曾祖母叫甚麼名字？'
```

只有讀題需要時才會發送結構化解析請求。`--evidence-only` 略過最終回答生成。status 若為 quotes_only，表示指定父系或母系的證據不足，只交付經節。沒有卡時 evidence 留空，除非指定只看證據，仍會以 D1 段落作答。文內角色與同人對應的證明經節另列在 evidence 字串中，units 為關係原文的出處。

## 重現實驗

沿用上面的 shell。依賴上一輪的 `evaluation/results_kg_ablation_20261217` 和 `evaluation/results_kin_auto_20261217`。可用 ABLATION_DIR 及 AUTO_DIR 指向相同資料的其他位置。重跑採新目錄，不覆蓋已存結果。

```bash
export KIN_EVIDENCE_DIR="evaluation/results_kin_evidence_$(date +%Y%m%d_%H%M%S)"
"$P" "$D/evidence.py"
"$P" "$D/run.py" v3 fresh
"$P" "$D/challenge.py"
"$P" "$D/challenge.py" collect
"$P" "$D/run.py" challenge
"$P" "$D/repeat.py"
```

challenge.py 在取樣前凍結程式，truth.json 依序存孫、父、祖父、上一代與每步經節。challenge_input 內沿用舊讀題程式的 fresh 檔名，這裡存的是 12 題新題。原始取樣的版本見 [first_freeze.json](first_freeze.json)，後續處理「的女兒是」衝突的變更見 [postcheck.diff](postcheck.diff)。使用修正版 [freeze.json](freeze.json) 再取樣與重建卡片後，問題、逐題卡片、提示、分數相同。新生成若回答不同，需另做判讀，不可沿用本次 TSV。

## 核對保存的本機原始紀錄

```bash
export KIN_EVIDENCE_DIR=evaluation/results_kin_evidence_20261217_r2
"$P" "$D/score.py"
"$P" "$D/check_repeat.py"
for f in scores.csv structural.tsv repeat_scores.csv summary.json changes.json truth.json freeze.json
do
  cmp "$D/$f" "$KIN_EVIDENCE_DIR/$f" || exit 1
done
"$P" "$D/test_view.py"
evaluation/.venv/bin/python -m pytest -q -p no:cacheprovider ragdata/tests/test_kin_evidence.py ragdata/tests/test_kin_extract.py ragdata/tests/test_person_identity.py
```
