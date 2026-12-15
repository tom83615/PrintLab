# Tasks

## 1. OpenSpec 規格與衝突對照建立

- [x] 1.1 建立 `rename-printer-final-review` 的 `proposal.md`、`specs/upstream-release-integration/spec.md`、`design.md`（含上游合併衝突對照手冊）與 `tasks.md`，並執行 `openspec validate "rename-printer-final-review"` 確認驗證通過。

## 2. 程式碼倉庫改名與引用更新

- [x] 2.1 以 `git mv` 將 `Context/x2d-final-review.md` 與 `Templates/Project/Review/x2d-final-review.md` 改名為 `printer-final-review.md`，更新內文移除 `X2D` 標題並調整內部模板路徑引用，確認新檔存在且舊檔移除。
- [x] 2.2 更新 `AGENTS.md`、`Context/workflow.md`、`Templates/Project/Review/README.md` 與 `docs/WORKFLOW_SYNC.md` 之引用與上游合併說明，並以 `git grep -ni "x2d-final-review"` 確認除允許之對照與歷史檔案外無殘留引用。

## 3. 外部正式資料空間與既有專案同步遷移

- [x] 3.1 將 `C:\Users\tom83\OneDrive\文件\PrintLab\Context\x2d-final-review.md` 改名為 `printer-final-review.md` 並更新內部引用與 `Context\workflow.md`，確認讀取內容與倉庫一致。
- [x] 3.2 將外部資料空間 `P001`～`P005` 專案之 `Review\x2d-final-review.md` 改名為 `Review\printer-final-review.md`、更新標題為機型中性文字並更新各專案 `Review\README.md`，同時確認 `P005\Review\mike-v003-*.md` 歷史稽核紀錄未遭修改。

## 4. 整體驗證與規格整備

- [x] 4.1 檢查外部資料空間無任何殘留 `x2d-final-review` 檔名或有效引用，確認程式碼倉庫 `git grep -ni "x2d-final-review"` 僅剩 `openspec/changes/archive/`、`docs/WORKFLOW_SYNC.md` 與待合併之規格對照內容。

## Workflow follow-up

- 執行 `openspec validate "rename-printer-final-review"` 與 `openspec archive "rename-printer-final-review" --yes` 完成歸檔。
- 檢查並補齊 `openspec/specs/upstream-release-integration/spec.md` 的 `## Purpose` 說明，執行 `openspec validate --specs`（0 failed、無 warning）與 `openspec list --json`（`changes` 為空）。
- 於 `tom83615` 分支單一 commit 提交全部相關變更（不執行 `git push`）。
