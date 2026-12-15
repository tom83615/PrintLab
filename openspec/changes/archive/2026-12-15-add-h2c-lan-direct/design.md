# Design

## Context

Phase 1 實測已確認 Bambu Lab H2C（韌體 `01.02.00.00`、`fs 00.00.16.62`）在無 Bambuddy 常駐服務的情況下，可透過純 Python 標準庫建立：
- **MQTTS `8883`**：`TLSv1.3` 握手成功（`CONNACK rc = 0`、`SUBACK rc = [0]`），`pushall` 單包最大達 `31,743 bytes`，並回報雙熱端（`device.extruder.info` `id=0/1`）、6 顆 `HS01 / 0.4 mm` 噴嘴（`device.nozzle.info` 包含活躍噴嘴 `0/1` 與刀庫噴嘴 `17..20`）、`AMS 0` / `AMS 1`（AMS 2 Pro）、`AMS 128`（AMS HT，單槽）與外掛虛擬槽 `vir_slot 254/255`。
- **Implicit FTPS `990`**：`vsFTPd 3.0.5`，須於 TCP 連線後立即包裹 TLS，並於資料通道 `ntransfercmd` 複用控制通道 TLS session；根目錄 `/` 存放 `.gcode.3mf`，另有 `/cache` 目錄。

既有專案之背景技術動因參見 [proposal.md](proposal.md)，規範需求參見 `specs/print-dispatch/spec.md` 與 `specs/printer-supply-snapshot/spec.md`。

## Goals / Non-Goals

**Goals:**
- 以零第三方套件依賴（僅 Python 標準庫 `ssl`, `socket`, `struct`, `ftplib`, `json`, `hashlib`, `time`, `uuid`, `zipfile`, `xml.etree.ElementTree`）完成 H2C 區網直連通道。
- 透過與既有 PrintLab 一致的鎖定、指紋、離線雙重稽核、不可自動重試回執與安全對帳模型，整合進 `core`、`bambuddy`、`official`、`prepared`、`workbench`、`supplies`、`workspace`、`dispatch_plan` 與 `cli`。
- 嚴格隔離區網 IP 與 `access_code`（僅存於受 ACL 保護之 `Runtime/private/h2c-lan.json`），所有產出檔、log、例外訊息與 CLI 回傳均完全脫敏。
- 100% 保留 Windows 官方 Bambu Studio 手動交接路線（`official_studio`／`bambu_studio`）與既有的 Bambuddy/X2D 路線。

**Non-Goals:**
- 不新增常駐背景 daemon 或安裝 Bambuddy / `paho-mqtt` / Node 原生送印助手。
- 不處理 Bambu Connect（由使用者自行移除）。
- 在獲得使用者實機核對與單次批准前，絕不執行任何上傳（`STOR`）或實體控制／列印指令。

## Decisions

### 1. 純 Python 標準庫 MQTTS 3.1.1 與增量合併
- **決策**：在 `Harness/printlab/bambu_lan_transport.py` 手寫精簡且可注入 mock socket 的 MQTT 3.1.1 客戶端，支援 1–4 bytes Remaining Length 編解碼（單包上限 `4 MiB`，可容納實測 `31,743+ bytes` 封包）、QoS 1 `PUBACK` 確認、broker 主動 `PUBLISH` QoS 1 自動回 ack 與 `PINGREQ`/`PINGRESP` 處理。
- **增量 `push_status` 合併**：H2C 會在 `pushall` 後陸續推送小型增量 `push_status` 封包；`merge_print_report(base, patch)` 對巢狀 `dict` 採遞迴合併（僅更新 `patch` 含有的鍵，列表與純量覆蓋），避免小型封包洗掉完整的 `device.nozzle`、`device.extruder` 或 `ams.ams` 欄位。
- **替代方案**：引入 `paho-mqtt`（目前 `Runtime/venv` 未安裝且增加第三方相依），故予以捨棄。

### 2. Implicit FTPS 990 與 TLS Session 複用
- **決策**：繼承 `ftplib.FTP_TLS`，覆寫 `connect()` 於 TCP 連線建立後**立即**進行 `ssl_context.wrap_socket` 再讀 `220` 歡迎字串；覆寫 `ntransfercmd()` 呼叫 `ftplib.FTP.ntransfercmd()` 取得明文資料 socket 後，以 `session=self.sock.session` 複用控制通道 TLS session。
- **預設 TLS 版本限制**：預設於 FTPS `SSLContext` 設定 `maximum_version = ssl.TLSVersion.TLSv1_2`（測試亦可注入自訂 context）。因 `vsFTPd 3.0.5` 在 TLS 1.3 下會非同步核發 session ticket，若客戶端緊接著打開資料通道可能取到無效或未就緒之 session 導致資料連線被拒；鎖定 TLS 1.2 可於控制握手完成時即刻取得穩定可複用之 session（亦符合 Phase 1 實測 `control_tls_version: "TLSv1.2"`）。
- **寫入關閉容錯**：資料傳輸結束呼叫 `conn.unwrap()` 時捕捉 `(ssl.SSLError, OSError)` 並確保關閉 socket，再由 `voidresp()` 驗收 `226` 完成碼；上傳前後皆列目錄檢查，**絕對拒絕覆蓋**遠端同名檔（大小寫不敏感）。

### 3. H2C 雙熱端、6 顆噴嘴與 AMS 2 Pro / AMS HT / 外掛映射
- **活躍雙噴嘴 vs Vortek 刀庫噴嘴**：H2C `device.nozzle.info` 同時回報 `id=0/1`（活躍雙噴嘴，其中 `id=1` 可能無晶片而回報 `sn="N/A"` 與 `stat & 1`）以及 `id=17..20`（`>= 16` 的機架刀庫噴嘴）。解析時嚴格以 `id < 16` 作為比對切片雙噴嘴的活躍噴嘴清單，接受 `sn == "N/A"` 的未帶晶片噴嘴但仍阻擋其他異常位元 `(stat & 6) != 0`；`id >= 16` 僅整理至脱敏欄位 `rack_nozzles`（剝除 `sn`）。
- **熱端溫度**：讀取 `device.extruder.info` 解析各熱端溫度與目標溫度（若整數編碼 `> 10000` 依低 16-bit 現溫 / 高 16-bit 目標拆解）。
- **AMS 2 Pro、AMS HT（`128`）與外掛虛擬槽（`254`/`255`）**：
  - `AMS 0` / `AMS 1`（槽位 `0..7`）檢查 `tray_exist_bits` 之 bit `aid * 4 + tid`。
  - `AMS HT`（`id = 128..135`，單槽 `tid = 0`）全域槽號為 `aid`（如 `128`），依實測 `tray_exist_bits = "100ff"`（`0x10000` 為 bit 16）檢查 bit `16 + (aid - 128)`，`ams_mapping2` 輸出 `{"ams_id": 128, "slot_id": 0}`。
  - 外掛虛擬槽 `vir_slot`：`254` 僅供左/副噴嘴（`nozzle 1`），`255` 僅供右/主噴嘴（`nozzle 0`）。組裝 `project_file` 指令時，依 Bambu H2 系列線纜格式將 `ams_mapping` 中的 `254`/`255` 轉為 `-1`，並同步帶上 `ams_mapping2: [{"ams_id": 254/255, "slot_id": 0}]`。
- **非 RFID 耗材容錯**：第三方或非 RFID PETG 料卷於遙測上常回報 `tray_sub_brands == ""` 且 `remain == -1`。預檢要求 `tray_type` 相符、槽位存在且非空、且若切片為支撐材則須通過 `bambuddy.validate_support_profile_identity`；僅在任務 `mapping` 顯式指定色彩或系列時才逐項核對，不因空字串子品牌或 `-1` 餘量而誤擋。

### 4. FTPS 目標路徑、`project_file` 組裝與離線雙重稽核
- **目標路徑**：預設上傳至根目錄 `/<remote_filename>`（對應 `url: "ftp:///<remote_filename>"`），若任務 `mapping.remote_dir` 顯式設為 `"/cache"` 則上傳至 `/cache/<remote_filename>`（對應 `url: "ftp:///cache/<remote_filename>"`）；遠端檔名帶入任務 `jid` 並確保唯一不碰撞。
- **離線雙重稽核**：送印前必同時通過 `slicer_guard.assert_safe_archive` 與 `inspection.inspect`（`bambu-printer-mcp` 離線檢查器），並核對 `Metadata/plate_<n>.gcode` 之 MD5（與 `Metadata/plate_<n>.gcode.md5` 一致）以及 `Metadata/plate_<n>.json` 的 `bed_type`（對照線纜值 `textured_plate` / `hot_plate` 等）。

### 5. 批准指紋、不可自動重試回執、韌體拒收與斷線對帳
- **指紋綁定非秘鑰身份**：`core.job_fingerprint` 在 `printer_provider == "bambu_lan"` 時納入非秘鑰 `lan_device_binding`（`lan_printer_model`, `lan_printer_serial`, `mqtt_port`, `ftps_port`），與 `printer_id == f"lan:{serial}"`、映射、`remote_dir` 及檔案雜湊共同構成批准指紋。`ip` 與 `access_code` 永遠不進入 `job.json`、`approval.json`、`dispatch.json` 或指紋。
- **單次送印原子回執順序**：
  1. 持 `core.lock("printer")` 檢查批准（30 分鐘效期）、無 `dispatch.json`、無其他活動任務、雙重離線稽核、新鮮遙測、FTPS 無同名檔。
  2. 先以 `fsync` 落盤 `dispatch.json`（`state="uploading"`, `command_sent=False`）與更新 `job.json`（`state="dispatching"`），才執行 Implicit FTPS 上傳。若上傳失敗，改寫 `dispatch.json`（`state="upload_failed"`, `command_sent=False`）與 `job.json`（`state="dispatch_unknown"`）並中止，絕不發送 MQTT 且絕不自動重試。
  3. 上傳成功後，重讀一次新鮮遙測與指紋確認設備和料槽未變，再落盤 `dispatch.json`（`state="start_requested"`, `upload_completed=True`, `command_sent=True`），最後以 QoS 1 送出單次 `project_file` 並觀測回覆視窗。
- **Developer Mode 與韌體授權拒收**：因 H2C 遙測 JSON 無顯式 `developer_mode` 布林欄位，預檢時設 `developer_mode: None` 並提示需由機台開啟 Developer Mode；若發送後收到 `err_code` 落在 `0x05024007..0x0502400B` 或新增 `HMS_0500-0500-0001-0007`（`attr=0x05000500, code=0x00010007`），立即記錄 `dispatch.json` `state="rejected"` 與 `job.state="dispatch_rejected"` 並回報明確原因，絕不重送。
- **斷線安全對帳**：`reconcile()` 僅接受遙測 `subtask_name` 與回執 `subtask_name`（或 `remote_filename` 去除副檔名）完全一致，或 `task_id`/`lan_task_id` 與 `submission_id` 相符；**嚴禁**使用通用路徑 `gcode_file == "/data/Metadata/plate_1.gcode"` 匹配任務。

## Risks / Trade-offs

- **[Risk] H2C 機台端未開啟 Developer Mode 或啟用授權校驗時，只讀探測仍會成功，直到首次送印才被韌體拒收** → **Mitigation**: 在 capability / 預檢結果明確標註 `developer_mode: null` 與「只讀連線不代表已開啟開發者模式寫入權限」，送印時完整捕捉 `0x05024007..0x0502400B` 與 `HMS_0500-0500-0001-0007` 並落盤不重試；首次實機送印前先向使用者核對開啟 Developer Mode。
- **[Risk] vsFTPd 3.0.5 TLS session ticket 或未完整關閉造成上傳中斷** → **Mitigation**: 預設使用 `TLSv1.2` + 控制通道 `session` 複用，對 `unwrap()` 做容錯並於上傳後再次驗證目錄清單與檔案大小；失敗時若未進入 MQTT 送印階段清楚標示 `upload_failed` (`command_sent=False`)。
- **[Risk] 區網 IP 或 `access_code` 在連線異常追蹤或測試輸出中外洩** → **Mitigation**: 所有傳輸層與工作流錯誤訊息經 `redact_secrets()` 脫敏；`public_binding()` 與所有持久 JSON 結構完全排除 `ip`、`access_code`、`username` 與標籤 UID；撰寫專用單元測試以合成秘鑰字串全面掃描輸出與落盤檔案。
- **[Risk] 本機 `bambu-printer-mcp` 或 `slicer_guard` 與 H2C 新版 Studio 切片格式互動異常** → **Mitigation**: 已事前以測試用 `3DBenchy-H2C-0.20mm-PETG-Textured-PEI.gcode.3mf` 實測確認兩者皆通過；並納入 `test_bambu_lan.py` 回歸驗證。
