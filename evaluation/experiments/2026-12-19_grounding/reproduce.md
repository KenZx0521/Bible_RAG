# 重算、重放與限制

## 重算指標

從儲存庫根目錄執行。先前實驗的配對重抽與經文索引程式沿用原檔。第一個命令區塊只需專案中的逐題表、評閱檔與 Python、NumPy，不讀取原典或模型。

```bash
set -e
X=evaluation/experiments/2026-12-19_grounding
export OPENBLAS_NUM_THREADS=1
evaluation/.venv/bin/python -B "$X/metrics.py"
PYTHONPATH=/mnt/ollama-data/bible_rag_store/tools/pytest_shim backend/.venv/bin/python -B -m pytest backend/tests -q -p no:cacheprovider
```

以下另需本機經文層、舊版 D1、staging 契約檔與這次的完整回答快取。逐筆核對參考題、回答雜湊、原模型請求、組間共用、初始來源順序、分數與節位，再重建 CSV、JSON 與本機檢視頁。

```bash
set -e
X=evaluation/experiments/2026-12-19_grounding
export OPENBLAS_NUM_THREADS=1
for name in metrics view; do
    PYTHONPATH=packages:evaluation evaluation/.venv/bin/python -B "$X/$name.py" --local
done
source "$X/env.sh"
backend/.venv/bin/python -B "$X/guards.py"
backend/.venv/bin/python -B "$X/conservative.py"
```

[本機閱讀頁](../../results_grounding_20261219/review.html)含完整回答、經文與參考答案。沿用專案慣例，只存放在本機忽略目錄。請勿對外散布。重新生成時應使用有語料權限的環境。

## 產生新結果

執行 [run.py](run.py) 的主查詢使用 `routers.query.rag_query`，比較 `base`、`candidate` 及只加同節核對的 `local`。舊版實測的程式、模型與輸入指紋在本機結果目錄的同名 JSON 中，正式第一輪的五個後端變更檔快照在 `measured/backend`。第一輪以後加入獨立開關及兩個由合成反例發現的衝突檢查。[guards.py](guards.py) 重放可用的 212 組後端、164 組 D1 同節核對條件，接手狀態和直接答案全數相同。新執行時，開關關閉給出同一控制路徑，不會把已開封的題組當成新的未見測試。

在獨立的 shell 中，可重跑生成到全新位置。需本機唯讀 staging、原模型、向量與圖譜服務，以及本機保留的前輪 D1 來源。以下命令不會更新部署。

```bash
set -e
X=evaluation/experiments/2026-12-19_grounding
source "$X/env.sh"
export GROUNDING_DIR="$(mktemp -d evaluation/results_grounding_repeat_XXXXXX)"
P=backend/.venv/bin/python
"$P" -B "$X/run.py" dev base
"$P" -B "$X/run.py" dev candidate
"$P" -B "$X/run.py" dev local
"$P" -B "$X/paired.py"
"$P" -B "$X/conservative.py"
"$P" -B "$X/run.py" holdout base candidate
"$P" -B "$X/revise.py"
"$P" -B "$X/revise.py" --excerpt
```

上列僅產生新答案。原始封存的 [pack.py](pack.py)、[second.py](second.py)、[metrics.py](metrics.py) 及 [view.py](view.py) 預設指向本次原始輸出。新答案若雜湊不同，需另建評分資料，不能沿用現有判讀。原匿名包依序使用 `pack.py DIS KIN MH TO P H`、`second.py` 及 `second.py --excerpt`。第二、三批只評未曾判過的題答。保守版直接核對或沿用的每份回答皆與盲評資料中的一份逐字相同。

## 比較方法

- 先固定[第一輪計畫](plan.md)。模型為本機 Gemma 4 E4B IT，版本 ee0ef602，溫度 0、種子 20261217、最終回答上限 10,000 tokens。讀題及排序沿用後端結構化呼叫。每一組一輪，依完整請求共用輸出，批次及硬體仍可能造成重生差異。後端共有四種圖策略，使用關鍵詞槽與融合 0.3。對比的是後端 R3 證據模式與同一模式加新功能，未改服務預設值。
- 研究 D1 使用前輪實際來源與讀題、補讀、卡片及經驗證答案。新增計算先於生成。全流程對照以 [paired.py](paired.py) 執行，保守版由 [conservative.py](conservative.py) 獨立重建。另做[逐項複核](review_plan.md)和[附原文](excerpt_plan.md)，均只用 V3。數字位置標記會與章節混淆，其 167 份試行另存本機，未納入正式成績。
- 評閱者看匿名回答、題目、標準答案與對應原典。每一相異題答由一個 AI 評閱，不是雙人盲評。題群分工，風格及是否附經文仍可能洩露方法。成績含 1,814 筆條件列、988 份相異題答。V3 共 154 題 × 10 組，開發試行 34 題 × 6 組，保留集 35 題 × 2 組。分母不可相加當作獨立樣本。
- 依 V3 77 群、開發試行 15 群、保留 15 群，使用種子 20261217、配對有放回重抽 10,000 次，取題目平均差的百分位區間。沒有校正多重比較，也沒有包含重新生成和評閱差異。後加變體均為探索性結果。
- [獨立命題保留集](holdout.md)在修改前由另一個 AI 從同版經文取樣，封存雜湊為 `2602fa5b53a3df63de599c28b4bce020784ad9940c5debf0325caf89e2953c10`。只對明列的 V3、34 題與可讀家系資料檢查重疊。自動核准審查拒絕選題程序擴查額外舊題檔，故不能保證排除所有歷史人物、背景和遠親。未對這批題目調整規則或選擇門檻。
- 基準第一次啟動的結構化請求記錄參數有誤，已隔離，從頭重測。隨後兩個工作程序的相同請求曾遇到寫入衝突，保留最先完成的檔案，加入互斥鎖並續跑。研究版 V3_MH_A24 有最終答案和出處，未留下該次完整生成請求。它在三個擴充生成條件均保留同一份答案，不追加複核或附原文，標示 `missing=1`。排除此題，原 D1、保守、補查、模型複核、原文組各答對 66、68、68、70、71 / 153，配對得失及錯引數均不變。主後端對照與保守 D1 都沒有這個缺口。

## 欄位

[results.csv](results.csv) 用 `qid,arm` 定位，`id` 取題號、空位元組與全文雜湊的前 12 碼，`answer_sha` 為全文 SHA-256。可依 id 查同目錄 grade_*.md 中的理由。`grade` 前碼為整題正誤，後碼為引文 S、E、N。`prior` 僅列原研究 D1 的舊判。`identified` 表示親屬計算接手，未涵蓋其他專門卡片。`add` 為有序來源最後新增的段數，`hits` 與 `steps` 只填寫可由後端實際起訖節位重算者。D1 子組從舊來源另作比較。

`calls` 計各條件的邏輯請求次數，包含讀題及排序，按條件計算會重複計入共用輸出。`input,output` 只計有完整 usage 的作答和複核呼叫，不含讀題、排序、檢索、前輪快取與評閱。研究 D1、D1local 留空。原文組直接使用同一經文輸入重新作答，不讀第一輪草稿。`draft_rejected` 記錄未核實標記，`clean` 在未另行複核的條件把含此類標記的回答排除在成功數之外，沒有刪除題目。統計見 [report.json](report.json)。
