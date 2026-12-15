---
name: printlab-h2c-lan-print
description: >-
  團隊共用的 Bambu Lab H2C 列印操作技能（Windows / PrintLab）。用於團隊成員或 Agent 查詢 H2C 即時狀態與耗材槽位、以 `bambu_lan` 區網直連通道切片、執行只讀雙重預檢與單次核准送印、追蹤或對帳列印進度，以及切換 Windows 官方 Studio 手動備援與排查區網異常時。
license: PolyForm Noncommercial 1.0.0; see the PrintLab repository LICENSE.md and NOTICE.txt.
---

# PrintLab · H2C 列印作業指南

本技能供團隊成員與任務小組快速執行 **Bambu Lab H2C 區網直連（LAN Direct：Implicit FTPS `990` + MQTTS `8883`，免 Bambuddy）**，並涵蓋 **Windows 官方 Bambu Studio 手動備援路線**。

> 所有 Windows CLI 一律在程式碼倉庫根目錄執行：
> `powershell -NoProfile -ExecutionPolicy Bypass -File .\Harness\bin\printlab.ps1 <子指令>`
> 未手動覆寫 `PRINTLAB_ROOT` 時，`printlab.ps1` 會自動指向正式設計資料空間與正式 `Runtime`，切勿在程式碼倉庫內另建第二份 `Project/`。

## 團隊角色邊界與安全紅線

1. **角色分工**：
   - **Nora（產品經理）**：只做拆解、指派與追蹤，嚴禁親自執行切片或列印。
   - **Chloe／Leo**：負責發布素材與平面編修，不觸發實體列印。
   - **Sarah／Mike**：Sarah 協助設備與材料判讀，Mike 協助工具／流程排查。
   - **作品任務小組或指定執行者**：依本技能流程執行預檢、交付切片、取得核准後單次送印與對帳。
2. **秘鑰零外洩**：區網憑據僅存放於本機 `Runtime/private/h2c-lan.json`。嚴禁印出、記錄或貼出真實區網 `ip`、`access_code` 或機台序號至終端、日誌、對話或 Git 追蹤檔案。
3. **兩段式授權**：切片完成後先交付模型預覽、時間與耗材預估並等待使用者明確指示要列印；`approve` 綁定檔案雜湊、設備身份與材料映射，有效期 **30 分鐘**。
4. **單次送印、嚴禁自動重試**：`submit --execute` 僅允許執行**一次**。若上傳失敗、指令逾時、連線中斷或狀態不明，**絕對禁止自動重試或換通道重發**，必先執行只讀 `reconcile`。

---

## 快速指令速查（Windows）

以下範例請替換 `<PID>`（專案 ID，如 `P001`）、`<JID>`（任務 ID，如 `J...`）與實際參數，每次操作前建議先以 `<子指令> --help` 核對當前參數：

| 目的 | 指令 | 是否會啟動列印 |
| --- | --- | --- |
| 查詢連線與設定摘要 | `.\Harness\bin\printlab.ps1 workspace connection` | 否（只讀） |
| 取得建議列印路線 | `.\Harness\bin\printlab.ps1 dispatch-plan --model "Bambu Lab H2C" --feeding ams` | 否（只讀） |
| 只讀 H2C 狀態與槽位 | `.\Harness\bin\printlab.ps1 lan status` | 否（只讀 MQTTS） |
| 只讀 MQTTS + FTPS 探測 | `.\Harness\bin\printlab.ps1 lan probe` | 否（只讀 MQTTS/FTPS） |
| 切片並綁定區網直連 | `.\Harness\bin\printlab.ps1 slice <PID> --machine <機型設定> --process <工藝設定> --filament <耗材設定> --bed-type "<板型>" --mapping-json '{"transport":"bambu_lan","use_ams":true,"ams_mapping":[<global_slot>],"remote_dir":"/"}'` | 否（離線切片） |
| 區網直連雙重預檢 | `.\Harness\bin\printlab.ps1 lan check <PID> <JID>` | 否（只讀預檢） |
| 核准單次列印（30 分內有效） | `.\Harness\bin\printlab.ps1 approve <PID> <JID> --confirmation "<使用者確認摘要>"` | 否（僅寫入核准） |
| 送印乾跑驗證（不建回執） | `.\Harness\bin\printlab.ps1 submit <PID> <JID>` | 否（只檢查就緒度） |
| 單次實機上傳並送印 | `.\Harness\bin\printlab.ps1 submit <PID> <JID> --execute` | **是（僅限一次）** |
| 只讀追蹤進度與斷線對帳 | `.\Harness\bin\printlab.ps1 reconcile <PID> <JID>` | 否（只讀對帳） |
| 轉為官方 Studio 手動包 | `.\Harness\bin\printlab.ps1 studio-copy <PID> <JID>` | 否（僅產出新未核准任務） |
| 轉手動官方 Studio 後人工對帳 | `.\Harness\bin\printlab.ps1 reconcile <PID> <JID> --outcome completed --task-name "<任務名>" --evidence "<觀察證據>" --source "<觀察來源>"` | 否（僅寫入紀錄） |

---

## 標準 6 步列印流程（H2C 區網直連）

### Step 1：只讀檢查 H2C 狀態與耗材槽位
執行 `lan status`（或含 FTPS 目錄確認的 `lan probe`），逐項確認：
1. `state` 為 `IDLE` 或 `FINISH`，`print_error == 0`，`hms_errors` 為空（`[]`），`sdcard == true`。
2. `temperatures.bed_target == 0`、`nozzle_target == 0` 且 `extruders` 目標溫度均為 `0`（機台無進行中加熱）。
3. `nozzles` 活動雙噴嘴直徑與流量規格符合預計切片（左副噴嘴 `id=1`、右主噴嘴 `id=0`；勿與 `rack_nozzles` `id >= 16` 混淆）。
4. 從 `material_slots` 查出目標料卷的 `global_slot` 編號、材質類型與建議噴嘴溫度區間（`0–15` 為 AMS、`128–135` 為 AMS HT、`254`/`255` 為左右外掛槽）。

### Step 2：切片並綁定 `bambu_lan`（先交付，不送印）
執行 `workspace profiles --model "Bambu Lab H2C"` 找出官方預設，確認實際裝上的打印板型（如 `Textured PEI Plate`），並以 `slice` 綁定 `bambu_lan`：
- `--mapping-json` 必填欄位：
  - `"transport": "bambu_lan"`
  - `"use_ams": true`（若使用外掛槽 `254`／`255` 則設為 `false`）
  - `"ams_mapping": [<global_slot>, ...]`（依使用到的切片耗材對應 `global_slot`）
  - `"remote_dir": "/"`（預設根目錄，除非已知機台要求 `/cache`）
- 確認輸出的 `job.json` 中 `configuration_issues` 為空且 `trial_only: false`。
- **交付切片給使用者**：說明版次、`JID`、分盤、選定打印板、耗材映射、預估耗時與克數，並**等待使用者明確要求列印**（此步驟禁止產生回執或送印）。

### Step 3：只讀 `lan check` 雙重預檢
使用者要求列印後，先執行只讀預檢：
```powershell
.\Harness\bin\printlab.ps1 lan check <PID> <JID>
```
確認輸出為：
- `"ok": true`、`"executed": false`、`"readonly": true`
- `"gcode_md5"`、`"remote_path"`、`"mappings.wire_ams_mapping"` 與 `"mappings.wire_ams_mapping2"` 正確
- `"ftps_check.ok": true`（無同名檔案覆蓋衝突）

### Step 4：實體核對、核准與乾跑驗證
1. 向使用者確認現場條件：**實際打印板與切片一致**、**熱床已清空**、**目標槽位與耗材正確**，以及首次或改過網路模式時確認機台已開啟 **LAN Only + Developer Mode**（H2C 遙測不會回報明確 `developer_mode` 布林值）。如需透過機台攝影機輔助檢查熱床淨空，可搭配 [printlab-h2c-camera](../printlab-h2c-camera/SKILL.md) 執行只讀 `bed-check`。
2. 取得確認後執行 `approve` 與不帶 `--execute` 的乾跑 `submit`：
   - `approve` 須於 30 分鐘內完成送印。
   - 乾跑 `submit` 須回傳 `"ready": true, "executed": false, "transport": "bambu_lan"` 且 `dispatch.json` 尚未建立。

### Step 5：執行唯一一次 `submit --execute`
```powershell
.\Harness\bin\printlab.ps1 submit <PID> <JID> --execute
```
- 系統只會進行單次：落盤不可重試回執 `dispatch.json` → Implicit FTPS 上傳至 `remote_path` → 重驗檔案與即時遙測 → 發送 QoS 1 MQTTS `project_file` → 監看實機回應並執行首次對帳。
- **嚴禁因任何錯誤連續再執行一次 `submit --execute`**。

### Step 6：只讀 `reconcile` 追蹤與實物驗收
- 送印剛進入 `PREPARE`／升溫階段或初始 10 秒視窗回報尚未匹配時，等候約 15–20 秒後執行只讀 `reconcile <PID> <JID>`（嚴格以 `subtask_name` 或 `submission_id` 比對，不誤認歷史任務）。
- `job_state` 轉為 `preparing` → `printing` 後，提醒使用者觀察首層附著與出料狀態（亦可用 [printlab-h2c-camera](../printlab-h2c-camera/SKILL.md) `--mode photo` 拍攝首層與完印留檔）。
- 完成後 `job_state` 會進入 `awaiting_physical_review`；**機器完成不等於實物合格**，須待使用者親自確認尺寸、外觀與功能後，再執行 `review` 與 `handoff`。

---

## 異常處置與 Windows 官方 Studio 備援

| 狀況 | 觀察到的現象 | 應採取的動作 |
| --- | --- | --- |
| 韌體授權拒收 | `dispatch_rejected`、`err_code` 為 `0x05024007..0x0502400B` 或 `HMS 0500-0500-0001-0007` | 停止勿重試；請使用者確認機台已開啟 **Developer Mode**，或改走下方 `studio-copy` 官方 Studio 路線。 |
| 送印超時／斷線／狀態不明 | `dispatch_unknown` 或 `dispatch.json` 為 `unknown` | **嚴禁重發**；先執行 `reconcile <PID> <JID>` 對帳實機當前任務狀態。 |
| 遠端檔名衝突 | `remote_file_exists` | 勿覆寫；如尚未實際送印且須重新啟動，應另建新任務，勿強制清除或覆蓋他檔。 |
| 使用者於機台取消列印 | 遙測顯示 `FAILED`、`fail_reason: 50348044`（`0x0300400C`） | 執行 `reconcile` 結案，請使用者清板並讓機台回到 `IDLE`/`FINISH`，再使用 `retry` 或新任務重新流程。 |
| 需保留 Bambu Cloud / Handy 或改人工送印 | 使用者明確指定保留雲功能，或區網無法送印 | 執行 `studio-copy <PID> <JID>` 產出獨立 `official_studio` 任務包（不重切、沿用同 G-code），請使用者在 Bambu Studio 開啟確認後按「送出」，事後以 `--outcome ... --task-name ...` 手動 `reconcile`。 |

詳細的 H2C 槽位索引、雙噴嘴對應、`bed_type` 映射、憑據檔格式與完整錯誤碼說明，請參閱：
[references/h2c-protocol-and-troubleshooting.md](./references/h2c-protocol-and-troubleshooting.md)
