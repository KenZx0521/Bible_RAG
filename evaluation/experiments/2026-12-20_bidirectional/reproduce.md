# 第十一輪重算方式

在專案根目錄執行。[第十輪版本與環境](../2026-12-20_semantic_plan/reproduce.md)提供基準資料說明。下列命令依序共用變數。

## 核對版本與評分

```bash
set -e
I=evaluation/experiments/2026-12-20_bidirectional
O=evaluation/results_bidirectional_20261220
P=backend/.venv/bin/python
V=evaluation/.venv/bin/python
export OPENBLAS_NUM_THREADS=1
python3 -B "$I/verify_inverse.py"
"$V" -B "$I/metrics_inverse.py"
```

[主版本](freeze.json) SHA-256 為 `0090d017ecd41adcbc42328879ff4c70ff9ddecf1793368c7f5e55c38bc4cc50`。[版本檢查](verify_inverse.py)會驗證 94 份後端與共用檔、主題檔、驅動、引擎及事前計畫，在暫存副本反套 [integration.patch](integration.patch)，排除新增模組後比對前輪 93 份檔案。另核對[追加版本](named_lock.json)對應同一主版本、追加題檔、驅動與計畫。

[統計程式](metrics_inverse.py)驗證 [results.csv](results.csv) 的 1,490 列資料、既有回答雜湊、舊評、匿名代號、題群、關係路徑、節引與來源覆蓋，重算須符合 [report.json](report.json) 和 [pairs.csv](pairs.csv)。`old` 為第十輪，`new` 為開啟 `use_bidirectional_kin` 的第十一輪。`right` 是整題答對，`supported` 要求整題答對且節引評為 S。雙向配對每組只計 forward 和 reverse 兩題，兩題皆滿足指標才得一分。題群配對重抽 10,000 次，種子 20261217，取第 2.5 與 97.5 百分位。開發、I 及 IX 分別計算。

## 從本機原始輸出重建

```bash
"$V" -B "$I/metrics_inverse.py" --export
"$V" -B "$I/view_inverse.py"
(
  source evaluation/experiments/2026-12-19_grounding/env.sh
  "$P" -B "$I/probe_inverse.py"
)
PYTHONPATH=/mnt/ollama-data/bible_rag_store/tools/pytest_shim "$P" -B -m pytest backend/tests -q -p no:cacheprovider
```

需要本機 RCUV、路由詞典與歷輪的 `evaluation/results_*`。逐筆比對兩版來源順序、上下文、前段決策、初稿與模型呼叫序列，依完整請求參數及類型核對模型快取。匿名代號是題號、零字元與回答全文串接後 SHA-256 前 12 碼。[逐題頁](../../results_bidirectional_20261220/review.html)包含完整回答及節引，只在本機保留。

[元件診斷](probe_inverse.py)從既有上下文還原經文標記。第一部分給定[上輪已判讀的角色](../2026-12-20_semantic_plan/direction_probe.csv)，比較新舊查證能力。第二部分在 I 組開封後找出兩端都有姓名的 6 對，先用已取回的指定範圍，再限制為出題者標記且已取回的經節。後者額外提供了正確範圍，僅用於解釋阻塞原因。兩部分均無新模型呼叫，也未更動正式評分。

## 在獨立副本重放查詢

需有空白的本輪輸出目錄、第十輪 685 題完整輸出和快取，以及歷輪私有紀錄。使用 staging `b20261218_cea0f690` 的 RCUV、PostgreSQL、Neo4j、BGE-M3、重排器與 Gemma 4 E4B IT。共用引擎驗證模型與編碼器版本。兩版 top_k 5、融合權重 0.3，圖譜策略、關鍵詞槽、親屬模組、語意解析及既有驗證相同。

```bash
mkdir -p "$O/cache"
cp --update=none evaluation/results_semantic_plan_20261220/cache/*.json "$O/cache/"
(
  source evaluation/experiments/2026-12-19_grounding/env.sh
  "$P" -B "$I/run_inverse.py" dev
  python3 -B "$I/review_inverse.py" dev
  "$P" -B "$I/run_inverse.py" freeze
  "$P" -B "$I/run_inverse.py" holdout
  python3 -B "$I/review_inverse.py" I
  "$P" -B "$I/named_run.py" freeze
  "$P" -B "$I/named_run.py" run
  python3 -B "$I/review_inverse.py" IX
)
```

開發集基準取自前輪，I 和 IX 各自先跑基準，再跑實驗組。實驗驅動略過已存在的輸出。若要重放同一批回答，可在空白副本帶入本輪完整模型快取。若重新生成的回答不同，須另存版本並重做匿名評閱後才可匯出。
