# 實驗重現與資料字典

所有命令都從專案根目錄執行。結果保留在本機的 `evaluation/results_revision_20261219`，沿用專案慣例避開 Git。此處收錄判讀、逐題指標、答案雜湊及重算程式，沒有將原始回答和完整經文加進版本庫。

## 不用模型重算

```bash
set -e
D=evaluation/experiments/2026-12-19_revision
P=evaluation/.venv/bin/python
export OPENBLAS_NUM_THREADS=1
"$P" -B "$D/score.py"
"$P" -B "$D/audit.py"
"$P" -B "$D/records.py"
```

前兩項只需此實驗目錄、NumPy 與主實驗的 `baseline.csv`。第三項核對舊版實驗檔，另需專案內其他紀錄。[舊結果重算](records.md)列出原版查核方式。

## 本機核對與產生閱讀頁面

以下需要原版 V3、經文層、各實驗的完整本機快取與兩個虛擬環境。預設資料根目錄為 `/mnt/ollama-data/bible_rag_store`。原典文字和完整模型回答仍有取用限制。雙擊產生的 [review.html](../../results_revision_20261219/review.html) 可離線比對，請留在有語料取用權限的環境。

```bash
set -e
D=evaluation/experiments/2026-12-19_revision
P=evaluation/.venv/bin/python
export OPENBLAS_NUM_THREADS=1
"$P" -B "$D/pilot_select.py"
"$P" -B "$D/blind.py"
"$P" -B "$D/conflicts.py"
PYTHONPATH=packages:evaluation "$P" -B "$D/recall.py"
( source evaluation/experiments/2026-12-17_kin_events/local.sh
  backend/.venv/bin/python -B "$D/fixed_units.py" )
"$P" -B "$D/score.py" --local
"$P" -B "$D/audit.py" --local
"$P" -B "$D/viewer.py"
```

`--local` 會依快取重建表格並檢查回答雜湊，未指定時核對現存檔案。歷史作答從模型生成、卡片、核對器、情節和追加的逐步關係檔取回。各輪只沿用當輪同輸入答案。發現歷史判分鍵或全文不合時程式停止。新題、元件比較與盲評皆不把標準答案送進生成提示。

## 需要新生成時

本機服務使用 Gemma 4 E4B IT 的 vLLM 相容端點 `127.0.0.1:8010`，快照 `ee0ef6023621cff504d758262d4e04895a5af4a2`。回答溫度 0、種子 20261217、上限 10,000 tokens，初讀 3,500，補讀 600。模型與原始提示沿用主版。執行時專案為 `a92b92c`，研究方法由 `2026-12-17_kin_events/freeze.json` 校驗。舊資料版本為 `b20261103_615c1ceb`。新題和元件對照以 `b20261218_cea0f690` 的 staging 唯讀庫為底，驗證共用層與模型指紋後，僅在獨立程序載入舊路由詞表。沒有部署變更。

以下使用獨立新目錄，先讀先前凍結的 D1 與讀題快取，再生成所需組合。並發上限一般為 12，追加元件為 28。並發與 vLLM 批次可能使相同種子的重生結果不同。每次重新產生的回答都需按雜湊重新配對，新增或改變的回答須重新評分，不能直接套用本輪的評閱檔。

```bash
set -e
D=evaluation/experiments/2026-12-19_revision
P=backend/.venv/bin/python
source evaluation/experiments/2026-12-17_kin_events/local.sh
export REVISION_DIR="$(mktemp -d evaluation/results_revision_repeat_XXXXXX)"
"$P" -B "$D/blind.py"
"$P" -B "$D/run_revision.py" v3
"$P" -B "$D/cards.py"
"$P" -B "$D/graphs.py"
"$P" -B "$D/pack.py" kin
"$P" -B "$D/pack.py" v3
"$P" -B "$D/edge_sample.py"
RAG_BUILD_ID=b20261218_cea0f690 "$P" -B "$D/retrieve.py" pilot
"$P" -B "$D/run_revision.py" pilot
"$P" -B "$D/extend.py" pilot
RAG_BUILD_ID=b20261218_cea0f690 "$P" -B "$D/retrieve.py" components
"$P" -B "$D/extend.py" components
"$P" -B "$D/pack.py" remaining
```

## 判讀和欄位

- [scores.csv](scores.csv) 以 `run, qid, arm, round` 唯一定位。六種 `run` 不可相加作獨立樣本。主比較 v3 有 462 列、新題 pilot 有 102 列、卡片 cards 有 188 列、圖版本 graphs 有 105 列、歷史 archive 有 880 列、元件 components 有 924 列。D1 在元件對照和主比較共用。卡片中的 24 題直接輸出有 17 題一般關係和 7 題情節。
- `id` 是題號、空位元組及回答全文的 SHA-256 前 12 碼。`answer_sha256` 是全文雜湊。`prompt_keys` 按呼叫順序紀錄完整請求雜湊。直接作答沒有最後生成請求。`calls`、`input_tokens`、`output_tokens` 均按單一條件執行成本計算，重用請求會重複列出。實體呼叫數請見本機核對結果。卡片與圖版本固定既有讀題，只記最後表達的成本。歷史成本欄留空。
- `right` 以 0 或 1 表示整題，`cite` 為引文 S、E、N。`original` 僅留存歷史原判。按題答識別碼列出兩份原始判讀 `review_A`、`review_B`，分歧時另列 `decision`。其餘留空。判讀表每行由識別碼、整題與引文代碼、判讀說明組成。每份答案附一個整體引文判定，評閱時逐條檢查，未將每節另建二元分數。評閱可能漏看簡寫或複合引文。引用事實正確不代表整題有完整證據。
- `cluster` 為本實驗內重抽群集。新題群號與舊家譜不合併。`steps` 是初始步驟召回，`all_hit` 是每一步均命中。`initial` 按順序列出來源，`supplement` 為卡片、人物辨認或驗證使用經節的聯集，可與初始來源重疊。`truncated` 記錄達到生成長度上限的階段。讀題未完成仍依規回退。來源及核對步驟均可在本機原始結果追溯。卡片和圖版本組沿用 D1，步驟命中可查主表同題 D1。兩組由 `fixed_units.py` 重建補查經節，逐一比對生成請求或程式答案。卡片的 `branch` 與 `has_card` 指原始可用條件，`method` 指當次實際表達方式。各子問結果記在判讀說明，沒有為每個子問另設分數欄。
- 主比較的 280 份題答中，與舊盲評或卡片試驗相同者共用判讀，其餘 255 份依隨機題序分兩批，[前 68 題](review_main_a.md)和[後 67 題](review_main_b.md)。元件對照的額外 258 份亦按題分半，見[前半](review_other_a.md)、[後半](review_other_b.md)。卡片與圖另增 [138 份](review_kin.md)。[新題 60 份](review_pilot.tsv)由主審在遮蔽條件的題答表上評分，已知整體分支計數。同題同答跨比較共用，只有歷史 275 份安排兩次獨立 AI 評閱。題目與資料版本曾用於開發，分批單評與人工裁決缺席都是限制。
- 儲存的回答已套用研究流程的引用章號修復，評閱看到的是交付版。兩輪原始卡片分數以 `linked` 為準，`evidence` 是較早的圖版。`checked` 是允許一般核對直接作答，`event` 另含事件分支。詳見[歷史基準](../2026-12-17_kin_events/baseline.py)。
