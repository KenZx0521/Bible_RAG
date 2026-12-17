# 從敘事辨識親屬角色

這是目前的[論文主架構](../../../docs/RESEARCH_ARCHITECTURE.md)。從專案根目錄執行 `bash evaluation/research.sh summary` 可驗證[跨版本基準表](baseline.csv)。`python3 evaluation/experiments/2026-12-17_kin_events/baseline.py --csv` 可將同一份表格輸出到標準輸出。

[研究紀錄](../../../docs/records/2026-12-17_kin_events.md) ｜ [實驗設計](design.md) ｜ [逐題分數](scores.csv) ｜ [角色、路徑與出處](role_paths.json) ｜ [改寫與反例](variations.tsv) ｜ [出生敘事](probe_scores.tsv)

## 離線重算

從專案根目錄執行，只用標準函式庫。核對[前版分數](../2026-12-17_kin_checked/scores.csv)、新回答判讀、每一步關係和程式答案雜湊。

```bash
D=evaluation/experiments/2026-12-17_kin_events
python3 "$D/summary.py"
```

scores.csv 每題一列，尾碼 2 代表重跑。prior 是前版 checked，quotes 只加經文，steps 加人物和逐步關係，full 加人物、關係和結論，event 直接採用程式答案。沒有觸發事件時四組都沿用同輪 prior。key 與 sha 分別是提示及回答 SHA-256 前 12 碼。原始模型回答存在本機，完整回答雜湊見[主判讀](judgments.tsv)和[追加判讀](steps_judgments.tsv)。

role_paths.json 的 actor 是敘事提到的人，未必是題目最後要問的親人。從 ids 起點依序讀到終點，F 為父親、M 為母親、E 為哥哥、H 為同父異母的兄弟群、O 為同父同母的哥哥。例子 MF 表示母親的父親。scene 是 D1 中必須命中的事件經節，units 是最終引用的經節，outside 是其中 D1 沒收錄的節號。少數 D1 段落只含半節，按節號計數。steps 列出追加條件實際提供的中間敘述。

## 真實查詢

依賴[前版環境](../2026-12-17_kin_checked/README.md)的 staging、本機模型和已鎖定的語料層。local.sh 只設定目前 shell。單題查詢依序取得 D1、前版人物解析與卡片，再嘗試事件辨識。輸出每題一行 JSON。method 為 event、checked 或 generated。事件未通過檢查時保留前版流程，模型仍有可能自行答錯。

```bash
D=evaluation/experiments/2026-12-17_kin_events
source "$D/local.sh"
P=backend/.venv/bin/python
"$P" "$D/ask_events.py" '在園中被蛇引誘、摘下樹上的果子來吃、又給她丈夫吃的那個女人，是以拿的甚麼人？'
"$P" "$D/ask_events.py" --evidence-only '有一位士師打敗亞捫人回到家的時候，拿着鼓跳舞出來迎接他的那個人，和從前對他說「你不可在我們父家承受產業」、把他趕走的那些人，是甚麼親屬關係？'
```

## 本機查核

沿用上述 shell。需要前版檢索與讀題快取、本次原始輸出。score_events.py 會重建提示、核對兩輪回答與評分並寫出表格。test_events.py 讀取現成 D1，另測衝突、誤接、缺經節與改寫。

```bash
"$P" "$D/score_events.py"
"$P" "$D/test_events.py"
for f in role_paths.json scores.csv freeze.json
do
  cmp "$D/$f" "$KIN_EVENTS_DIR/$f" || exit 1
done
```

## 新一輪生成

使用獨立目錄。依賴前次 `evaluation/results_kin_checked_20261217_r2` 與其上游本機快取。前版每個提示都要通過雜湊比對。

```bash
export KIN_EVENTS_DIR="evaluation/results_kin_events_$(date +%Y%m%d_%H%M%S)"
"$P" "$D/batch.py" generate
"$P" "$D/probe.py" collect
"$P" "$D/steps_only.py"
```

batch.py 產生 quotes、full 的兩輪輸出。probe.py 先記錄方法雜湊，再依出生句型取樣及實際查詢。steps_only.py 是看過主實驗後新增的對照，會檢查沒有把目標稱謂寫進額外提示。回答若不同須另行判讀，原 TSV 不能套用。首次方法見 [first_freeze.json](first_freeze.json)，後續問句與拒絕條件的變更見 [postcheck.diff](postcheck.diff)。[最終指紋](freeze.json)也反映 batch.py 預設輸出路徑改為 r2。最終版重建的主題組提示與原版相同，沿用同一批原始回答。
