# Print Dispatch Specification

## Purpose

讓 PrintLab 在不依賴 Bambuddy 佇列服務的情況下延續已批准列印任務，並在設備或供料證據不足時安全阻止發送。

## Requirements

### Requirement: Use the official Studio path without Bambuddy
PrintLab SHALL support its official Bambu Studio handoff for an approved print task without requiring Bambuddy configuration or queue access.

#### Scenario: Prepare an approved Studio handoff
- **WHEN** a task has a valid model and slice binding, current required device and material evidence, and user approval
- **THEN** PrintLab prepares the official Studio handoff with the approved task identity and does not submit it to a Bambuddy queue

#### Scenario: Bambuddy is not configured
- **WHEN** the user uses the supported official Studio handoff and has not configured Bambuddy
- **THEN** PrintLab does not block the handoff solely because Bambuddy is absent

### Requirement: Bind manual Studio tasks to a local printer identity
When Bambuddy is not configured, PrintLab SHALL bind each prepared task to the locally configured Studio printer name, model, and serial number, and SHALL include that identity in task approval validation.

#### Scenario: Studio printer identity is missing
- **WHEN** a user prepares or approves a task without a complete local Studio printer identity
- **THEN** PrintLab identifies the missing identity and does not approve or reserve the task for dispatch

#### Scenario: Studio printer identity changes
- **WHEN** the configured Studio printer identity changes after a task was prepared or approved
- **THEN** the existing approval becomes invalid and PrintLab requires a newly bound task

### Requirement: Block dispatch when required evidence is unknown
PrintLab SHALL 由使用者主動啟動送印。缺少逐任務的就緒、裝料、清板及授權事實 SHALL NOT 單獨阻擋送印。即時設備狀態顯示離線、忙碌、故障、明確等待清板或發送結果不明時 SHALL 繼續阻擋。

#### Scenario: Required routing cannot be verified
- **WHEN** 使用者準備、批准或送出未指定噴嘴路線的任務
- **THEN** PrintLab SHALL 接受通過其他檢查的任務，且略過舊任務記錄的噴嘴路線欄位

#### Scenario: Current device readiness is unavailable
- **WHEN** 缺少逐任務的就緒或清板確認
- **THEN** PrintLab SHALL 依即時設備狀態執行適用的檢查

#### Scenario: Manual Studio handoff requires current observations
- **WHEN** 使用者執行官方 Studio 手動交接
- **THEN** PrintLab SHALL 依檔案完整性與印表機身份核對交接條件

#### Scenario: 檢查材料與文件
- **WHEN** 送印流程核對切片及實際料槽
- **THEN** PrintLab SHALL 保留板型、材料來源及身份、切片完整性和設備身份檢查

### Requirement: Reconcile the same approved task without a Bambuddy queue
PrintLab SHALL preserve task identity and report dispatch outcome as unknown until the official Studio handoff has an observable result; it SHALL NOT retry an uncertain dispatch automatically.

#### Scenario: Studio handoff outcome is uncertain
- **WHEN** PrintLab cannot determine whether the official Studio handoff reached the printer
- **THEN** PrintLab records an unresolved outcome and requires reconciliation before another submission

#### Scenario: User records a manual observation
- **WHEN** the user reconciles a no-Bambuddy Studio task with the exact expected task name and an observation source
- **THEN** PrintLab records the observation against the same task without contacting a printer service or creating a new dispatch

### Requirement: 驗證 H2C Studio 交接切片

PrintLab SHALL 使用支援 H2C 切片設定的獨立離線檢查器。檢查證據 SHALL 與選定切片的 SHA-256、機型與盤號相符。

#### Scenario: H2C 單材料切片

- **WHEN** 檢查 Bambu Studio 02.09.01.70 所產生的有效 H2C 單材料切片
- **THEN** 檢查結果可辨識其首層溫度設定並回傳相符的檢查證據

#### Scenario: 檔案檢查未通過

- **WHEN** 檢查失敗或證據不符合檔案、機型或盤號
- **THEN** 不建立 Studio 送印回執

### Requirement: Windows 官方 Studio 直接手動送印

Windows 無 Bambuddy 的官方 Studio 路線 SHALL 允許使用者以 Studio 直接送出已準備的列印檔。

#### Scenario: 準備手動送印

- **WHEN** Agent 核對已批准的 Windows 官方 Studio 列印檔
- **THEN** PrintLab SHALL 回傳已核對的檔案與設備資訊，且不建立限時預約或派發回執
- **AND** 使用者 SHALL 可直接在 Studio 按「送出」

#### Scenario: 未預約的手動送印事後對帳

- **WHEN** 對帳帶有已批准任務的精確 Studio 任務名稱、觀察結果及來源，且任務指紋與批准一致
- **THEN** PrintLab SHALL 在同一任務下登記已觀察的結果，不接觸設備或重新送印

#### Scenario: 舊版預約

- **WHEN** 已有相符的舊版手動送印回執且提供了精確 Studio 任務觀察
- **THEN** PrintLab SHALL 允許在原紀錄上對帳

### Requirement: 當前列印任務須符合專案版本
工作台 SHALL 只將當前模型版本的任務選為預設當前任務，並保留歷史任務的查閱方式。

#### Scenario: 指標指向舊版任務
- **WHEN** 專案指標指向舊版任務
- **THEN** 工作台不將該任務顯示為當前任務

#### Scenario: 舊專案缺少明確指標
- **WHEN** 專案缺少任務指標
- **THEN** 工作台在當前版本的任務中選取最新一筆，如無符合條件者則不選取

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
