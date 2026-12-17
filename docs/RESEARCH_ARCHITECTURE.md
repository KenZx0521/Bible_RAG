# 論文主架構與實驗基準

自 2026-12-17 起，論文後續實驗以 **D1 檢索、親屬核對、事件角色推理與模型生成** 為主要架構。以 `kin_events` 的 **event** 欄作為目前比較基準。指定這個基準的理由是每一條有出處的親屬路徑都可查核，證據足夠時可直接回答，其他問題仍能交給模型。完整提示與直接作答在本次開發集同分。

[逐題基準表](../evaluation/experiments/2026-12-17_kin_events/baseline.csv) ｜ [推論路徑](../evaluation/experiments/2026-12-17_kin_events/role_paths.json) ｜ [方法指紋](../evaluation/experiments/2026-12-17_kin_events/freeze.json) ｜ [論文發現](../paper/record/2026-12-17_kin_events_findings.md) ｜ [部署架構](ARCHITECTURE.md)

## 主要入口

在專案根目錄執行。前兩個指令只需要 Python 標準函式庫和 Git 中的檔案。

```bash
bash evaluation/research.sh summary
bash evaluation/research.sh check
bash evaluation/research.sh ask '在園中被蛇引誘、摘下樹上的果子來吃、又給她丈夫吃的那個女人，是以拿的甚麼人？'
```

`summary` 核對已記錄的程式指紋並按題號重建基準表，再顯示兩輪分數。`check` 另重算歷次親屬實驗的判讀與配對統計。`ask` 在獨立程序讀取本機 staging 及模型，支援一次多題和 `--evidence-only`，詳見[環境與重跑說明](../evaluation/experiments/2026-12-17_kin_events/README.md)。正式 API 繼續使用 r15 流程。本次決策沒有切換服務或寫回圖層。

## 查詢如何產生答案

```mermaid
flowchart TD
    Q["問題"] --> D["D1 檢索與重排"]
    D --> R["親屬意圖、人物候選與經節核對"]
    P["人物圖、王朝表、經文與人名標記"] --> R
    R --> C{"取得親屬證據卡？"}
    C -->|有| V{"關係方向和全部子問都有證據？"}
    V -->|有| K["checked　按路徑與欄位組裝答案"]
    V -->|不足| G["generated　模型依 D1 與可用證據回答"]
    C -->|無| E{"事件角色與關係路徑能唯一確定？"}
    P --> E
    E -->|能| A["event　依事件與關係推導稱謂"]
    E -->|不能| G
```

1. **取得段落。** [D1](../evaluation/experiments/2026-12-17_kg_ablation/collect.py) 延用既有路由、BGE-M3、重排器和排序融合。可走圖的路由使用兩輪候選擴展與有條件的末位替換。R1、R2 沿用不走圖結果。保留事件查表及 BM25 附加段。此選擇固定親屬實驗的檢索條件，對一般題的取捨見[走圖消融](records/2026-12-17_kg_ablation.md)。
2. **辨識人物與親屬方向。** [經文證據](../ragdata/src/ragdata/kg/kin_evidence.py)配合[圖譜補強](../evaluation/experiments/2026-12-17_kin_checked/links.py)及[人物消歧](../evaluation/experiments/2026-12-17_kin_checked/resolve.py)，用有經節出處的關係處理同名、別名和父母方向。主要方案不載入早期人工補邊表。
3. **選擇作答方式。** 有卡時[逐步核對](../evaluation/experiments/2026-12-17_kin_checked/verified.py)每個子問。缺卡時以 D1 的敘事線索比對[局部事件角色](../evaluation/experiments/2026-12-17_kin_events/episodes.py)，核對[動作方向及關係](../evaluation/experiments/2026-12-17_kin_events/event_query.py)。未具名角色只存在於相關事件。允許從圖譜與語料補取 D1 以外的經節。其餘由模型生成，仍可能發生誤答。

## 2026-12-17 基準

資料使用 `b20261103_615c1ceb` 和 `graph@46c0eefacbf2`。模型為本機 Gemma 4 E4B，溫度 0，種子 20261217。檢索與編碼器設定見 [run.json](../evaluation/experiments/2026-12-17_kg_ablation/run.json)。每格依序為第一、第二輪完整答對數。兩輪共用圖、讀題、程式答案及沒有改變的同輪請求。

| 階段 | V3 親屬 35 題 | 家譜 8 題 | 家譜 12 題 |
|---|---:|---:|---:|
| plain　D1 無卡 | 5、2 | 6、6 | 6、8 |
| evidence　自動補強圖與模型 | 18、15 | 7、7 | 11、11 |
| linked　再補人物和關係 | 24、20 | 7、7 | 11、11 |
| checked　核對子問後選擇作答方式 | 28、26 | 7、7 | 11、11 |
| quotes　缺卡題補事件原文 | 27、27 | 7、7 | 12、12 |
| steps　再提供角色和中間關係 | 30、30 | 7、7 | 12、12 |
| full　再提供最後稱謂給模型 | 33、32 | 7、7 | 12、12 |
| **event　主要方案，能確認的事件由程式回答** | **33、32** | **7、7** | **12、12** |

表中最後四列都是從 checked 分出的對照，只改變 7 題。V3 最終有 17 題由親屬核對回答、7 題由事件推理回答、11 題由模型回答。`baseline.csv` 的 method 記錄逐題實際作答方式，`event_1`、`event_2` 記錄整體主方案得分，1 表示完整答對。proof_units 收錄程式作答的經節。未觸發新規則的一般題只檢查分流，不能由此推論其生成品質。

**研究限制。** 全部 55 題均作開發用途，採單一 AI 判讀。追加的 6 題出生敘事兩版均為 4/6，新事件規則沒有命中。後續比較需保留這份基準，另按未參與規則設計的家庭或故事切分測試集，分別量測人物辨識、稱謂、證據支持與誤接率。

## 實驗沿革

[圖譜與 RAG 審視](records/2026-12-17_kg_rag_review.md) → [走圖消融](records/2026-12-17_kg_ablation.md) → [人工補強對照](records/2026-12-17_kin_auto.md) → [自動經文補強](records/2026-12-17_kin_evidence.md) → [人物與子問核對](records/2026-12-17_kin_checked.md) → [事件推理](records/2026-12-17_kin_events.md)。

Git 保存程式、題號、衍生分數、判讀、方法指紋及經節索引。原始檢索段落、完整模型輸出、模型權重與資料庫保留在本機。離線檢查可重算表格和核對已保存的判讀，重新生成需要原始資料及服務。
