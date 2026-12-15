# Proposal

## Why

本機實際使用的設備為 Bambu Lab H2C，而非 X2D。上游 `AFangTeam/PrintLab` 原本以相容為由保留的 `x2d-final-review.md` 檔名與 `# X2D 最終製作 Review` 標題，在日常操作與閱讀上容易造成機型認知混淆；因此將其全面改名為機型中性的 `printer-final-review.md`，並在 OpenSpec 中明文化檔案路徑對照與上游合併衝突處理規則，方便日後與上游同步時快速收斂 `git merge` 衝突。

## What Changes

- 將程式碼倉庫與外部正式資料空間中的 `x2d-final-review.md` 全面改名為 `printer-final-review.md`，並移除模板內的 `X2D` 標題字樣。
- 更新倉庫與外部正式資料空間中所有現行工作流程與專案 Review 說明文件的引用，同步改為 `printer-final-review.md`。
- 更新 `docs/WORKFLOW_SYNC.md`，記載改名事實與上游合併規範。
- 於 `upstream-release-integration` 規格中新增「機型中性最終製作 Review 命名規範與上游合併對照規則」作為日後解決衝突的契約。

## Capabilities

### New Capabilities

### Modified Capabilities
- `upstream-release-integration`: 新增機型中性最終製作 Review 命名規範，以及日後合併上游 `AFangTeam/PrintLab` 時針對 `x2d-final-review.md` 改名／刪除／重建衝突的對照與合入規則。

## Impact

- 程式碼倉庫文件：`AGENTS.md`、`Context/workflow.md`、`Context/printer-final-review.md`（原 `Context/x2d-final-review.md`）、`Templates/Project/Review/printer-final-review.md`（原 `Templates/Project/Review/x2d-final-review.md`）、`Templates/Project/Review/README.md`、`docs/WORKFLOW_SYNC.md`。
- 外部正式資料空間（`C:\Users\tom83\OneDrive\文件\PrintLab`）：`Context/printer-final-review.md`、`Context/workflow.md`，以及既有專案 `P001`～`P005` 的 `Review/printer-final-review.md` 與 `Review/README.md`。
- 不影響範圍：`Harness/` 與 `scripts/` 程式碼（經查無任何路徑寫死）、`openspec/changes/archive/` 內已封存歷史文件，以及 `P005/Review/mike-v003-*.md` 歷史工作區狀態稽核紀錄。
