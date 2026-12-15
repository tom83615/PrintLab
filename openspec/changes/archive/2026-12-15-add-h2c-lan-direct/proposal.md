# Proposal

## Why

PrintLab 在 Windows 上目前僅能透過官方 Bambu Studio 手動交接路線或外部 Bambuddy 服務進行設備狀態讀取與列印送出，缺乏免常駐服務、原生直連 Bambu Lab H2C 的區網通道。Phase 1 已實測驗證純 Python 標準庫可透過 Implicit FTPS（埠 `990`）與 MQTTS（埠 `8883`）直連 H2C，因此現在需要將此區網直連能力納入 PrintLab 的統一批准、單次送印與只讀對帳工作流，同時完整保留既有的 Windows 官方 Studio 手動路線。

## What Changes

- 新增純 Python 標準庫實作的 H2C 區網直連傳輸層（MQTTS `8883` 與 Implicit FTPS `990`，零額外第三方套件相依、零 Bambuddy 常駐服務依賴）。
- 新增 H2C 區網直連工作流與工作台發送器（`bambu_lan`），支援只讀狀態查詢、離線 3MF 雙重稽核（`slicer_guard` ＋ `bambu-printer-mcp` 離線檢查器）、H2C 雙噴嘴／AMS 2 Pro／AMS HT／外掛虛擬槽映射、FTPS `/` 或 `/cache` 不可覆蓋上傳、批准指紋綁定、不可自動重試回執、韌體授權拒收識別與斷線安全對帳。
- 整合至 PrintLab 既有核心模組（`core`、`bambuddy`、`official`、`prepared`、`workbench`、`supplies`、`workspace`、`dispatch_plan`、`cli`），並新增 `printlab lan status|probe|check` 只讀子指令。
- 嚴格執行秘鑰安全衛生：區網憑據只從 `Runtime/private/h2c-lan.json` 讀取，區網 IP 與 `access_code` 不得寫入受追蹤檔案、日誌、錯誤訊息、回執、觀測檔或 CLI 輸出。
- 完整保留既有 Windows 官方 Studio 手動路線（`official_studio`／`bambu_studio`）與既有的 Bambuddy／X2D 路線，兩者共存互不影響。
- **不在本變更範圍內**：移除或處理 Bambu Connect（由使用者自行處理）；雲端帳號同步或 MakerWorld 收藏匯入。

## Capabilities

### New Capabilities

<!-- 無須建立重複的新 capability，全部沿用現有 print-dispatch 與 printer-supply-snapshot 規格目錄。 -->

### Modified Capabilities

- `print-dispatch`：新增免 Bambuddy 的 H2C 區網直連（`bambu_lan`）只讀預檢、單次送印、不可自動重試回執、精確任務對帳與憑據脫敏規範，同時維持既有官方 Studio 手動路線不變。
- `printer-supply-snapshot`：新增 `bambu_lan` 即時區網遙測與多機組供料槽（AMS 2 Pro、AMS HT `id=128`、外掛虛擬槽 `254`/`255`、雙活躍噴嘴）解析，並明確區分即時遙測與 OpenSpoolMan 快照之來源邊界。

## Impact

- 新增模組：`Harness/printlab/bambu_lan_transport.py`、`Harness/printlab/bambu_lan.py`、`Harness/printlab/lan_sender.py`。
- 修改模組：`Harness/printlab/core.py`、`Harness/printlab/bambuddy.py`、`Harness/printlab/official.py`、`Harness/printlab/prepared.py`、`Harness/printlab/workbench.py`、`Harness/printlab/supplies.py`、`Harness/printlab/workspace.py`、`Harness/printlab/dispatch_plan.py`、`Harness/printlab/cli.py`。
- 新增測試：`Harness/tests/test_bambu_lan.py`（全離線與 mock 單元測試，不發送任何實體列印或控制指令）。
- 外部依賴：無新增第三方套件，僅使用 Python 標準庫及既有的離線稽核工具鏈。
