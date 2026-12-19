# 重現第二輪配對試驗

由專案根目錄執行。原始回答、模型請求快取和離線檢視頁留在本機忽略目錄，供具備經文資料的環境使用。可攜資料包含逐題表、引文雜湊、題目、評語、程式雜湊和分組統計。

## 從逐題表重算

沿用前一輪的 `results.csv` 與 2026-12-19_revision 的 `score.paired`。僅需 Python、NumPy 和專案內資料。重算程式會比對舊答雜湊、前判、匿名評語和統計報告。

```bash
set -e
Y=evaluation/experiments/2026-12-19_witness
export OPENBLAS_NUM_THREADS=1
evaluation/.venv/bin/python -B "$Y/metrics.py"
PYTHONPATH=/mnt/ollama-data/bible_rag_store/tools/pytest_shim backend/.venv/bin/python -B -m pytest backend/tests -q -p no:cacheprovider
```

本次 1,815 項通過、26 項跳過。[35 項新增端對端測試](../../../backend/tests/test_kin_witness.py)包含啟用條件、模擬家系、正反方向、長幼與姻親、王朝證據、主語轉換、否定、指代、跨節名單、同名及額外子問。

## 重放與重新產生本機評閱資料

依賴[前輪環境及輸出](../2026-12-19_grounding/reproduce.md)，包含 staging b20261218_cea0f690、本機 RCUV、圖譜、PostgreSQL、BGE-M3、reranker 和 vLLM Gemma 4 E4B IT。前輪 [run.py](../2026-12-19_grounding/run.py)檢查模型版本、索引指紋及圖譜健康。兩組都啟用 R3、圖譜四策略、關鍵詞槽、top_k 5、融合 0.3。模型設定沿用上輪。若本機回放已存在，原驅動器會核對問題並跳過既有檔案。要重跑推理可另指定空的 `WITNESS_DIR`，並將同一快取複製過去。後處理腳本固定讀取下列正式目錄。

```bash
set -e
X=evaluation/experiments/2026-12-19_grounding
Y=evaluation/experiments/2026-12-19_witness
W=evaluation/results_witness_20261219
P=backend/.venv/bin/python
V=evaluation/.venv/bin/python
source "$X/env.sh"
mkdir -p "$W/cache"
cp --update=none evaluation/results_grounding_20261219/cache/*.json "$W/cache/"
"$P" -B "$Y/replay_backend.py" dev
"$P" -B "$Y/replay_backend.py" freeze
"$P" -B "$Y/replay_backend.py" holdout
"$P" -B "$Y/probe.py"
for part in dev W T
do
  "$V" -B "$Y/pack.py" "$part"
done
"$V" -B "$Y/metrics.py" --export
"$V" -B "$Y/audit.py"
"$P" -B "$Y/diagnose.py"
"$V" -B "$Y/view.py"
```

- `dev` 的前版取自原快取。舊問題回放時禁止對新提示發出生成請求。另用 D1 既有來源及先前生成結果做獨立比較。新規則只處理先前未經程式接手的題目。
- `freeze` 檢查或首次建立 [freeze.json](freeze.json)。已存在時雜湊不同會停止，不會替換定版資料。`holdout` 核對程式、計畫和題組雜湊後，僅取題號與問句。題號只供索引，未放入模型提示。`probe` 用同一版本和另一份[題組雜湊](probe_lock.json)。W 和 T 都先跑舊流程，再跑新流程，完全一樣的請求重用模型輸出。
- `pack.py` 以題號、空字元及全文的 SHA-256 前 12 碼建立匿名代號。dev 16 題共 40 份不同回答，涵蓋後端和 D1。W 共 42 份，T 共 21 份。當時由未見條件的 AI 依題包及 RCUV 判讀，評語保存於 `grade_*.md`。若重跑後全文改變，須重新匿名評讀，不能移用原判。
- `results.csv` 共 471 組配對。`prior` 保留舊版本的歷史判讀，`grade` 是本輪所用分數。`proof` 是新核對種類。`calls` 留空代表 D1 未在此實驗重算模型用量。`report.json` 的 `added` 為新接手數。`false_take` 僅指事前分為 neither 卻被直接作答的案例。
- `diagnose.py` 僅在試驗完成後檢查 W，將題目對照已固定的路由及問句規則。`evidence` 是至少符合一種候選問法但未接手，不能據此認定人物已正確解析。`audit.py` 以經節鍵、順序和統一空白後的全文核對新增回答。`citations.csv` 中初始內容缺少的逐題節次，與檢索新增段數及資料庫讀取次數不同。
