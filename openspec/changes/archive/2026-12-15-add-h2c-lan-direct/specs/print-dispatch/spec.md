# Spec Delta

## ADDED Requirements

### Requirement: H2C 區網直連單次送印（免 Bambuddy）
PrintLab SHALL 支援以純 Python 標準庫透過 Implicit FTPS（埠 `990`）與 MQTTS（埠 `8883`）直連 Bambu Lab H2C 執行只讀狀態檢查與經批准後的單次送印，無需配置 Bambuddy，且 SHALL 完整保留既有 Windows 官方 Studio 手動交接路線。

#### Scenario: 區網只讀探測不發起上傳或控制指令
- **WHEN** 使用者執行區網只讀查詢或任務預檢（含無 `--execute` 之送印檢查）
- **THEN** PrintLab SHALL 僅透過 MQTTS 發布只讀查詢並經 FTPS 檢查目錄清單，不執行檔案上傳、加熱、移動、停止或 `project_file` 送印指令

#### Scenario: 雙重離線切片稽核與 H2C 雙噴嘴／槽位映射驗證
- **WHEN** 檢查或送印綁定為 `bambu_lan` 的 H2C 切片任務
- **THEN** PrintLab SHALL 驗證檔案 SHA-256、板型一致、雙重離線啟動與 G-code 稽核、`plate_<n>.gcode` MD5、活躍雙噴嘴規格，以及 AMS 2 Pro、AMS HT（`128`）或外掛虛擬槽（`254`/`255` 對應雙噴嘴）映射

#### Scenario: 非 RFID 與第三方耗材容錯核對
- **WHEN** 目標 AMS 槽位或外掛虛擬槽載入非 RFID 耗材（`tray_sub_brands` 為空或 `remain` 為 `-1`）
- **THEN** PrintLab SHALL 依材料類型、存在狀態與顯式指定之色碼或系列核對，不得因缺少 RFID 子品牌或餘量百分比而誤擋，但材質不符或支撐材誤配時 SHALL 阻擋送印

#### Scenario: FTPS 目標路徑綁定與拒絕覆蓋
- **WHEN** 準備並上傳 H2C 切片檔至印表機儲存空間
- **THEN** PrintLab SHALL 預設上傳至 `/`（對應 `ftp:///<filename>`），僅當任務映射顯式指定 `remote_dir: "/cache"` 時上傳至 `/cache`（對應 `ftp:///cache/<filename>`），且在遠端已存在同名檔時 SHALL 拒絕覆蓋並中止上傳

#### Scenario: 批准指紋綁定非秘鑰設備身份
- **WHEN** 使用者批准 `bambu_lan` 任務或執行前核對指紋
- **THEN** 任務指紋 SHALL 綁定 `printer_provider: "bambu_lan"` 與非秘鑰 `lan_device_binding`（機型、序號與埠號），當設備身份、映射或檔案變更時既定批准 SHALL 失效

#### Scenario: 捕捉並結構化回報韌體授權拒收
- **WHEN** 送出 `project_file` 後印表機回覆授權拒收錯誤碼（`0x05024007` 至 `0x0502400B`）或新增 `HMS_0500-0500-0001-0007` 告警
- **THEN** PrintLab SHALL 標記回執為已拒收、記錄結構化拒收原因並提示檢查機台 Developer Mode 設定，且 SHALL NOT 自動重送

#### Scenario: 與 Windows 官方 Studio 手動路線並存
- **WHEN** 同一工作區同時設定本機 Studio 印表機身份與 H2C 區網憑據
- **THEN** 綁定 `bambu_studio` 的手動路線與綁定 `bambu_lan` 的直連路線 SHALL 各自依任務路由執行而互不干擾

### Requirement: 區網直連回執不可自動重試與斷線對帳
PrintLab SHALL 於任何寫入印表機的動作前落盤持久化回執，在結果未明或失敗時阻擋重複送印，並僅能透過只讀對帳依精確任務識別重新核對狀態。

#### Scenario: 上傳前落盤回執並處理上傳失敗
- **WHEN** 啟動已批准 `bambu_lan` 任務的實際送印且 FTPS 上傳失敗
- **THEN** PrintLab SHALL 先寫入回執再嘗試上傳，失敗時標記回執為 `upload_failed`（`command_sent: false`）與任務為結果待核對，SHALL NOT 送出 MQTT 指令，且 SHALL 阻擋後續重複送印

#### Scenario: 發送後斷線或逾時標記未知並阻止重試
- **WHEN** MQTTS 發布 `project_file` 期間或之後發生斷線、PUBACK 逾時或觀測視窗未確認
- **THEN** PrintLab SHALL 保留已寫入的持久化回執並標記任務需要對帳，SHALL NOT 自動重試或允許重複發起同一任務

#### Scenario: 精確任務名稱與編號對帳且不誤判通用路徑
- **WHEN** 對 `bambu_lan` 任務執行只讀對帳
- **THEN** PrintLab SHALL 僅以精確 `subtask_name` 或 `submission_id`（`task_id`）匹配即時遙測，不得以通用 `gcode_file`（如 `/data/Metadata/plate_1.gcode`）歸屬任務；斷線時 SHALL 保留上次任務狀態並標註觀測不可用

### Requirement: 區網憑據與隱私衛生
PrintLab SHALL 僅從本機受保護私密目錄讀取 H2C 區網憑據，且 SHALL NOT 將 `access_code` 或區網 IP 寫入受 Git 追蹤檔案、任務記錄、回執、觀測快照、日誌或介面輸出。

#### Scenario: 拒絕符號連結憑據檔並完整脫敏輸出
- **WHEN** 讀取 `Runtime/private/h2c-lan.json` 或於連線錯誤、預檢、送印與對帳期間產生任何輸出或檔案
- **THEN** PrintLab SHALL 拒絕符號連結之憑據檔，並確保所有 CLI 輸出、例外訊息、任務與回執 JSON 皆完全不包含區網 IP 與 `access_code`
