# 第三輪重算與版本說明

在專案根目錄執行。沿用第二輪本機 staging b20261218_cea0f690、RCUV、Gemma 4 E4B IT、BGE-M3、reranker、Neo4j、PostgreSQL 與[生成設定](../2026-12-19_witness/reproduce.md)。所有對照開啟圖譜、四策略、R3 證據、關鍵詞槽、融合 0.3 與 top_k 5。第三輪另外啟用 `use_kin_semantics`，語意選擇用本機 JSON 回應、溫度零、關閉 thinking、上限 80 tokens。原查詢和模型結果留在本機忽略目錄。

## 重算

以下命令不需推理服務。需 Python、NumPy、patch 和儲存庫資料。前三個命令中的逐題計算會檢查已存報告。版本驗證在暫存資料夾反向套用兩份差異檔，依序核對每版的 85 份程式雜湊。

```bash
set -e
Z=evaluation/experiments/2026-12-19_semantic
V=evaluation/.venv/bin/python
export OPENBLAS_NUM_THREADS=1
"$V" -B "$Z/assess.py"
"$V" -B "$Z/chapter_score.py"
"$V" -B "$Z/final_report.py"
python3 -B "$Z/verify.py"
PYTHONPATH=/mnt/ollama-data/bible_rag_store/tools/pytest_shim backend/.venv/bin/python -B -m pytest backend/tests -q -p no:cacheprovider
```

- [第一次定版](freeze.json)對應 [replay.py](replay.py) 和 [report.json](report.json)。先跑 dev，再固定版本，才開封 S。另以 [transfer.py](transfer.py) 跑 F。[probe_route.py](probe_route.py) 只在研究程序內將 F 中 R2 的檢索後核對放行，未改檢索階段。這些程式須使用第一次定版的程式碼才可重放。
- [章節定版](chapter_lock.json)對應 [chapter_run.py](chapter_run.py) 的 regression 和 chapter。舊資料 307 題只比較第一次定版與放行單章的差異，新題 R 使用第二輪原版對照。報告見 [chapter_report.json](chapter_report.json)。
- [目前版本](final_lock.json)對應 [regression.py](regression.py) 和 [regression.json](regression.json)。若輸出有變化，強制驗證是否回到已經評讀的回退答案。最終表的 old 欄一律取第二輪結果，chapter 欄為放行單章，final 為方向修正版。
- 若要重放舊版本，先在獨立副本中反向套用 `direction.patch` 取得章節版，再反向套用 `chapter.patch` 取得初版。用 `patch -R -p1` 於副本根目錄操作，不要在正在使用的工作目錄覆寫。重放前在該副本執行 `source evaluation/experiments/2026-12-19_grounding/env.sh`，使用 `backend/.venv/bin/python -B`。快取取自 `evaluation/results_witness_20261219/cache`。已存在的問題結果會被跳過。每版鎖檔記錄原始當時程式與對應資料，不能把新執行的結果混入其他版本。
- 後處理使用 `review.py dev`、`review.py S`、`review.py F`、`chapter_review.py` 產生匿名題包。當時以題號和完整回答去重，方法隱去後由 AI 對照原典判讀。不同全文需另行評分。`assess.py --export`、`chapter_score.py --export`、`final_report.py --export` 依序核對本機原始資料後重建可攜表。`decisions.py` 產生初版讀題紀錄，`diagnose.py` 使用初版程式檢查 S 與 F 未接手階段。`view.py` 產生 [離線逐題檢視](../../results_semantic_20261219/review.html)。
- [測試檔](../../../backend/tests/test_kin_semantic.py)從查詢端點驗證親屬核對、引用、回退和最終回答。模型選擇在測試中依指定案例模擬，實驗使用本機實際模型。
