# Design

## Context

動機見 [proposal.md](proposal.md)。經盤點現況：
- 程式碼層（`Harness/`、`scripts/`）未硬編碼 `x2d-final-review.md`；`Harness/printlab/core.py` 建立新專案時透過 `template.rglob("*.md")` 自動複製 `Templates/Project/` 內全部 `.md` 檔。
- 僅工作流與專案文件（`AGENTS.md`、`Context/workflow.md`、`Context/x2d-final-review.md`、`Templates/Project/Review/x2d-final-review.md`、`Templates/Project/Review/README.md`、`docs/WORKFLOW_SYNC.md`）與外部正式資料空間（`Context/` 及 `P001`～`P005`）仍使用或指向舊檔名與 `X2D` 標題。

## Goals / Non-Goals

**Goals:**
- 將現行最終製作 Review 文件與模板改為機型中性的 `printer-final-review.md` 與機型中性標題。
- 同步更新外部正式資料空間 `Context/` 與既有專案 `P001`～`P005` 的 `Review/` 模板與說明，確保所有活躍專案接續一致。
- 提供明確可查的「上游合併衝突對照與處理手冊」，作為日後 `git merge` 上游 `AFangTeam/PrintLab` 時的標準操作依據。

**Non-Goals:**
- 不修改任何 Python／JavaScript 程式碼與自動化測試邏輯。
- 不追溯改寫 `openspec/changes/archive/` 內已封存的歷史紀錄，也不修改 `P005/Review/mike-v003-*.md` 歷史稽核快照。

## Decisions

### 1. 採用 `git mv` 全面改名並於 `docs/WORKFLOW_SYNC.md` 與 OpenSpec 記錄映射
- **選擇方案**：直接將倉庫檔案以 `git mv` 改名為 `printer-final-review.md`，並在 `docs/WORKFLOW_SYNC.md` 與本規格保留對照表。
- **替代方案**：保留 `x2d-final-review.md` 僅改內文標題（雖可減少上游路徑衝突，但使用者明確表示無 X2D 設備且希望以 `printer-final-review.md` 命名，避免混淆優先）。
- **理由**：`git mv` 可維持歷史脈絡，且配合下述合併衝突手冊即可於未來 merge 時迅速將上游改動合入對應檔案。

### 2. 既有專案 `P001`～`P005` 同步遷移、歷史稽核檔維持凍結
- **選擇方案**：同步將 `P001`～`P005` 的 `Review/x2d-final-review.md`（均處於「狀態：未開始」）與 `Review/README.md` 更新為 `printer-final-review.md`；針對 `P001` 第 1 行原本的簡體字「`# X2D 最終制作 Review`」與 `P002`～`P005` 的「`# X2D 最終製作 Review`」統一更新為「`# 最終製作 Review`」。
- **保留凍結**：`P005/Review/mike-v003-*.md` 內提及的 `x2d-final-review.md` 屬於當時 git status 的歷史稽核證據，不予篡改。

## 上游合併衝突對照與處理手冊（Upstream Merge Conflict Playbook）

日後從 `upstream`（`AFangTeam/PrintLab`）合併新版本時，請依下表處理對應衝突：

### 路徑與標題映射表

| 上游路徑 / 標題 | 本分支（`tom83615`）對應路徑 / 標題 |
|---|---|
| `Context/x2d-final-review.md` | `Context/printer-final-review.md` |
| `Templates/Project/Review/x2d-final-review.md` | `Templates/Project/Review/printer-final-review.md` |
| `# X2D 最終製作 Review` | `# 最終製作 Review` |
| `## X2D 雙 AMS 與輔助支撐設定核對（適用時填寫）` | `## 雙 AMS 與輔助支撐設定核對（適用時填寫）` |
| 文件內對 `` `x2d-final-review.md` `` 的引用 | 一律改為 `` `printer-final-review.md` `` |

### 衝突解決標準步驟

1. **當 Git 報告 `modify/delete`、`rename/delete` 或上游重新建立 `x2d-final-review.md` 時**：
   - 先檢視上游在 `Context/x2d-final-review.md` 或 `Templates/Project/Review/x2d-final-review.md` 新增／修改的 diff 內容。
   - 將上游新增或調整的有效檢查項目、流程步驟移植到對應的 `Context/printer-final-review.md` 或 `Templates/Project/Review/printer-final-review.md`。
   - 保留本分支的機型中性標題，以及本分支既有的客製項目（包含「`## 版本交付必填檢查`」與 Spoolman `TD` 透光值防透底規範）。
   - 若 Git 在工作區還原了 `Context/x2d-final-review.md` 或 `Templates/Project/Review/x2d-final-review.md`，確認實質內容已合入後立即執行 `git rm -f` 刪除舊檔。
2. **當 `AGENTS.md`、`Context/workflow.md`、`Templates/Project/Review/README.md` 或 `docs/WORKFLOW_SYNC.md` 發生引用衝突時**：
   - 合併上游新的文字說明後，將所有現行引用統一指向 `printer-final-review.md`。
   - `docs/WORKFLOW_SYNC.md` 應持續保留「已改名為 `printer-final-review.md`」之說明，不恢復舊段落敘述。
3. **合併完成後自我檢查**：
   - 執行 `git grep -ni "x2d-final-review"`，確認除了 `openspec/changes/archive/`、`openspec/specs/upstream-release-integration/spec.md` 與 `docs/WORKFLOW_SYNC.md` 的對照說明外，現行文件皆無殘留 `x2d-final-review`。
   - 同步檢視外部正式資料空間（`C:\Users\tom83\OneDrive\文件\PrintLab\Context\`）是否需要併入對應流程更新。

## Risks / Trade-offs

- [未來合併上游時 Git 自動偵測 rename 失敗或重建舊檔] → 透過本手冊明確對照路徑與檢查命令（`git grep -ni "x2d-final-review"`），人工可在數分鐘內安全移植內容並清除舊檔。
- [程式碼倉庫與外部資料空間若不同步可能產生引用不一致] → 本次變更與未來合併均須同步檢查外部資料空間的 `Context/` 與專案 `Review/`。
