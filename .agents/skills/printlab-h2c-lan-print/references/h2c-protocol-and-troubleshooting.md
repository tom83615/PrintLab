# Bambu Lab H2C 區網直連技術與排障參考

本文件彙整 `Harness/printlab/bambu_lan.py` 與 `Harness/printlab/bambu_lan_transport.py` 的協定規格、H2C 硬體映射及異常排查步驟，供團隊進階排查與設備設定參考。

> 警告：本文件所有範例皆採佔位符。切勿將真實 `<LAN_IP>`、`<ACCESS_CODE>` 或 `<SERIAL>` 寫入任何受 Git 追蹤的檔案或日誌。

---

## 1. H2C 料槽編號與 `ams_mapping` / `ams_mapping2` 對照表

PrintLab 驗證切片與現場遙測後，會自動將任務中的 `mapping.ams_mapping` 展開為 H2C `project_file` 所需之扁平 `ams_mapping` 與物件陣列 `ams_mapping2`：

| `global_slot` 範圍 | 硬體位置 | `wire_ams_mapping` 值 | `wire_ams_mapping2` 物件 | 備註 |
| --- | --- | --- | --- | --- |
| `0` – `3` | AMS 0（第 1–4 槽） | `0` – `3` | `{"ams_id": 0, "slot_id": 0..3}` | `ams_id = slot // 4`, `slot_id = slot % 4` |
| `4` – `7` | AMS 1（第 1–4 槽） | `4` – `7` | `{"ams_id": 1, "slot_id": 0..3}` | 同上 |
| `8` – `11` | AMS 2（第 1–4 槽） | `8` – `11` | `{"ams_id": 2, "slot_id": 0..3}` | 同上 |
| `12` – `15` | AMS 3（第 1–4 槽） | `12` – `15` | `{"ams_id": 3, "slot_id": 0..3}` | 同上 |
| `128` – `135` | AMS HT（第 1–8 台單槽） | `128` – `135` | `{"ams_id": <128..135>, "slot_id": 0}` | 遙測以 `tray_exist_bits` 位元 `16 + (ams_id - 128)` 判定 |
| `254` | 左外掛槽（`vir_slot 254`） | `-1` | `{"ams_id": 254, "slot_id": 0}` | 固定對應左副噴嘴（實體噴嘴 `1`），`use_ams` 須為 `false` |
| `255` | 右外掛槽（`vir_slot 255`） | `-1` | `{"ams_id": 255, "slot_id": 0}` | 固定對應右主噴嘴（實體噴嘴 `0`），`use_ams` 須為 `false` |
| `-1` | 該專案耗材槽本次未使用 | `-1` | `{"ams_id": 255, "slot_id": 255}` | 本盤未用到的耗材位置一律填 `-1` |

### 雙噴嘴與切片映射規則
- **雙活動噴嘴 vs. Vortek 刀庫**：`device.nozzle.info` 中 `id < 16` 為活動擠出噴嘴（`id=0` 右主噴嘴、`id=1` 左副噴嘴）；`id >= 16`（如 `17..20`）屬 Vortek 刀庫噴嘴，不會當作活動噴嘴驗證。
- **無晶片噴嘴容許條件**：當噴嘴 `sn == "N/A"` 時（`has_chip = false`），遙測容許 `stat` bit 0（`1`）；但若 `(stat & 6) != 0` 仍視為異常並阻擋送印。
- **物理噴嘴索引**：`slicer_guard.filament_nozzles()` 透過切片的 `filament_map`（1-based 邏輯擠出器）與 `physical_extruder_map`（H2C 官方預設通常為 `["1", "0"]`）解析實體噴嘴。
- **多色／雙噴嘴校準旗標**：當本盤實際用到的活動噴嘴數量 `< 2` 時，`nozzle_offset_cali` 送 `0`；`>= 2` 時送 `2`。固定送 `bed_leveling = 0`、`auto_bed_leveling = 2`（自動床平模式）。
- **第三方耗材寬容**：非 RFID 料卷在遙測中常顯示 `remain: -1`、`tray_sub_brands: ""`；`bambu_lan` 會檢驗 `exists`、`tray_type` 與明確設定的顏色／系列（若有指定），不強制要求非 RFID 料卷具剩餘克數百分比。

---

## 2. 支援的 H2C 打印板名稱對應表

`slice --bed-type` 與實機設定的 `curr_bed_type` 必須與現場實際裝上的板型一致，並按下列對照映射為 MQTT `bed_type` 參數：

| Bambu Studio / PrintLab 名稱 | `project_file` `bed_type` 值 |
| --- | --- |
| `Textured PEI Plate` | `textured_plate` |
| `Cool Plate` | `cool_plate` |
| `Engineering Plate` | `engineering_plate` |
| `High Temp Plate` | `hot_plate` |
| `Smooth PEI Plate / High Temp Plate` | `hot_plate` |
| `Supertack Plate` | `supertack_plate` |

---

## 3. 本機區網憑據檔結構與權限要求

- **路徑**（Windows 正式 Runtime，受本機帳號權限保護、**絕對不進 Git**）：
  `%LOCALAPPDATA%\PrintLab\production\Runtime\private\h2c-lan.json`
  （若以 `PRINTLAB_RUNTIME_ROOT` 覆寫，則位於 `<PRINTLAB_RUNTIME_ROOT>\private\h2c-lan.json`；禁止使用符號連結）。
- **檔案結構範本**（全為佔位符）：

```json
{
  "schema_version": 1,
  "model": "Bambu Lab H2C",
  "serial": "<SERIAL>",
  "ip": "<LAN_IP>",
  "username": "bblp",
  "access_code": "<ACCESS_CODE>",
  "mqtt_port": 8883,
  "ftps_port": 990,
  "saved_at": "<ISO8601_UTC>"
}
```

- **Windows ACL 收緊確認**：建檔或變更憑據後，建議以 `icacls` 確認檔案關閉繼承且僅限目前登入使用者存取：

```powershell
icacls "$env:LOCALAPPDATA\PrintLab\production\Runtime\private\h2c-lan.json" /inheritance:r /grant:r "$env:USERDOMAIN\$env:USERNAME:(F)"
```

---

## 4. 傳送通道技術細節（純 Python 標準庫）

- **MQTTS `8883`**：使用 Python 標準庫 `ssl` + `socket` 實作 MQTT 3.1.1（不依賴 `paho-mqtt`）。H2C 單筆 `pushall` 狀態封包可超過 `31 KB`，編解碼支援最高 4 MiB 剩餘長度並進行巢狀增量合併（`merge_print_report`）；控制命令採 **QoS 1** 並等待 `PUBACK`，逾時或通訊異常會立即關閉 Socket，不重送封包。
- **Implicit FTPS `990`**：基於 `ftplib.FTP_TLS` 於 TCP 連線建立後立即包裹 TLS，採用 `login(..., secure=False)` + `prot_p()`，控制通道預設限制 `TLSv1.2` 並於資料通道 `ntransfercmd` 複用控制通道 `session` 以配合 H2C `vsFTPd 3.0.5`；僅允許存取 `/` 與 `/cache`（預設 `/`），上傳前檢查不覆蓋既有檔案，上傳後再以目錄列舉與 `SIZE` 核對位元組數。
- **機台識別**：H2C 遙測頂層 `model_id` 可能為空字串，須搭配 `get_version` 的 `ota` 模組（`product_name` + `sn`）雙重核對序號與 `H2C` 機型。

---

## 5. 常見錯誤與對帳排查表

| 錯誤／狀態標記 | 可能原因 | 建議排查與處置步驟 |
| --- | --- | --- |
| `err_code` 在 `0x05024007` – `0x0502400B`，或 `HMS 0500-0500-0001-0007` | 機台端未開啟區網寫入權限（Developer Mode 未啟用或網路模式權限受限） | **停止勿重試**。請使用者在機台觸控螢幕核對開啟 LAN Only + Developer Mode，或執行 `studio-copy` 改走官方 Studio 手動路線。 |
| `dispatch_unknown` 或 `dispatch.json` 狀態為 `unknown` | QoS 1 送出後監看視窗逾時、Socket 中斷或尚在解包 | **嚴禁重發**。先等 15–20 秒執行只讀 `reconcile <PID> <JID>`，依實際 `subtask_name` / `submission_id` 確認印表機是否已接單。 |
| `matching_task: false`（無報錯） | H2C `gcode_file` 固定回報 `/data/Metadata/plate_1.gcode`，或機台尚未切換至本任務 | **勿以 `gcode_file` 強行比對**。等待機台完成檔案解析後重跑只讀 `reconcile`，確認 `subtask_name` 或 `task_id` / `lan_task_id` 與回執一致。 |
| `FAILED` 且 `fail_reason: 50348044`（`0x0300400C`） | 使用者或螢幕端主動取消任務 | 執行 `reconcile` 同步任務為終態後，請使用者確認熱床與擠出狀態已清理並回到 `IDLE`/`FINISH`，再透過 `retry` 或新任務重送。 |
| `remote_file_exists` | 印表機 `/` 或 `/cache` 已存在同名 `<JID>.gcode.3mf` | PrintLab 預設拒絕覆蓋以防重複執行；先對帳舊任務結果，確認安全後使用新的任務 ID 切片送印。 |
| `Task approval expired after 30 minutes` | 取得 `approve` 後超過 30 分鐘才執行 `submit` | 先跑只讀 `lan check` 確認設備與切片仍一致，再由使用者確認並重新執行 `approve`。 |
| `Fresh H2C LAN telemetry (within 30 seconds) is required` | MQTTS 回報已超過 30 秒或連線失敗 | 檢查 H2C 電源與區域網路連線，執行 `lan status` 或 `lan probe` 確認有收到新鮮 `pushall` 回報。 |
| 雙重離線稽核失敗（`slicer_guard` / `inspection.inspect`） | 切片包 MD5 不符、`plate` 缺失、官方 G-code 模板或啟動升溫指令異常 | 檢視對應訊息並用正確官方預設重新切片；不得繞過離線稽核直接 FTPS/MQTT 發送。 |
