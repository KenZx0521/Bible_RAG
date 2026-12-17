# 親屬問答的逐步核對實驗

[研究紀錄](../../../docs/records/2026-12-17_kin_checked.md) ｜ [設計](design.md) ｜ [固定方法](freeze.json) ｜ [逐題得分](scores.csv) ｜ [新回答判讀](judgments.tsv) ｜ [人物補讀](audit.csv) ｜ [新增關係](extra_links.json) ｜ [後續三題](transfer_scores.json)

## 離線重算

從專案根目錄執行。僅需 Python 標準函式庫與專案內上輪及本輪的表格。

```bash
D=evaluation/experiments/2026-12-17_kin_checked
python3 "$D/summary.py"
```

分數為整題正確的 0 或 1。baseline 是上輪 full，linked 是補人物與經文關係後的模型生成，checked 在能確認所有支援的子問時改用程式作答。尾碼 2 代表第二輪。changed 表示提示有變，direct 表示已用程式答案。before、after 是產生證據卡的狀態，reason 是採用程式作答的類型或保留原生成的原因。units 收錄程式答案引用的經節。key 是提示的 SHA-256 前 12 碼，其他 sha 欄是回答的 SHA-256 前 12 碼，空白代表沿用前一條件。判讀表依題號及完整回答雜湊索引。原始檢索、讀題和模型輸出留在本機。

## 單題或多題查詢

需要與[前版](../2026-12-17_kin_evidence/README.md)相同的本機 staging、原始經文層、圖層、王朝表、向量與重排模型、8010 連接埠的指定 Gemma 版本。從根目錄在獨立 shell 執行。單題不需要評分表或之前跑出的問答快取。

```bash
D=evaluation/experiments/2026-12-17_kin_checked
source "$D/local.sh"
P=backend/.venv/bin/python
"$P" "$D/ask_checked.py" '以色列王拿答的祖母叫甚麼名字？經文說她是甚麼身分？' '猶大王希西家的祖父，他的母親是誰？是誰的女兒？'
"$P" "$D/ask_checked.py" --evidence-only '何弗尼是以迦博的甚麼人？'
```

每題輸出一行 JSON。method 為 checked 時可看 fields、units 和 answer，generated 時可由 reason 查出為何交回模型。evidence 是提供給模型的原文與圖譜卡。程式核對時可額外引用原始檢索、王朝對應的經節。只有文字原文時 status 仍可能是 quotes_only，若能另用王朝父名和同節兒子句交叉核對，程式可回答。加上 `--evidence-only` 會略過最終回答。此入口會算實驗用的多種檢索候選，沒有測量正式服務延遲。

## 核對本機原始實驗

下列指令使用 local.sh 設定的預設目錄。保留上輪修正版結果，依題重新建卡、重驗提示、逐題答案、判讀和新抽樣。測試會讀取原始語料及已保存的 D1 來源。

```bash
"$P" "$D/test_checked.py"
"$P" "$D/evaluate.py"
"$P" "$D/audit.py"
for f in scores.csv audit.csv extra_links.json freeze.json
do
  cmp "$D/$f" "$KIN_CHECKED_DIR/$f" || exit 1
done
"$P" evaluation/experiments/2026-12-17_kin_evidence/test_view.py
evaluation/.venv/bin/python -m pytest -q -p no:cacheprovider ragdata/tests/test_kin_evidence.py ragdata/tests/test_kin_extract.py ragdata/tests/test_person_identity.py
```

## 重新生成

沿用相同的 shell。依賴上輪的 D1、初讀、問題及提示快取。每次新生成指定不同輸出目錄，避開已保存的檔案。

```bash
export KIN_CHECKED_DIR="evaluation/results_kin_checked_$(date +%Y%m%d_%H%M%S)"
"$P" "$D/anchors.py"
"$P" "$D/batch_check.py"
"$P" "$D/transfer.py"
"$P" "$D/transfer.py" collect
"$P" "$D/evaluate.py" inspect
```

本輪曾先試跑提示，修正同章同名解法後從相同 17 份補讀另開目錄重跑。正式記錄取 `evaluation/results_kin_checked_20261217_r2`。batch_check.py 的兩輪只送出改變過的提示。transfer.py 在抽樣前記下程式指紋，collect 用實際檢索比較兩版。inspect 產生 review.json 供判讀。生成若有不同，須按新雜湊另存判讀，原表不可套用。audit.py collect 是分數以外的延長補讀診斷，會先比對 transfer_scores.json 保存的三題回答雜湊。
