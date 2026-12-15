# Printer Supply Snapshot Specification

## Purpose

讓 PrintLab 從 OpenSpoolMan 取得印表機 AMS 與外掛料卷配置，同時保留快照來源和可信邊界，供材料準備及使用者核對。

## Requirements

### Requirement: Read printer supply snapshots from OpenSpoolMan
When OpenSpoolMan is configured, PrintLab SHALL use its supported printer and supply-slot data for the device supply view and identify OpenSpoolMan as the source.

#### Scenario: Show configured AMS slots
- **WHEN** the user views the device and OpenSpoolMan returns a supported slot snapshot
- **THEN** PrintLab displays printer identity, AMS groups, slot assignments, and empty slots represented by that source

#### Scenario: OpenSpoolMan is unavailable or unsupported
- **WHEN** the OpenSpoolMan service cannot be read or its response is unsupported
- **THEN** PrintLab identifies the source failure and does not silently present Bambuddy data as the OpenSpoolMan snapshot

### Requirement: Preserve snapshot confidence boundaries
PrintLab SHALL 區分 OpenSpoolMan 快照與即時遙測，並保留未知的遙測時間、料卷重量及設備狀態。

#### Scenario: 顯示耗材槽位
- **WHEN** 使用者查看設備耗材槽位
- **THEN** PrintLab SHALL 顯示料槽、材料資料與已知的線材透光值（`TD`），並省略噴嘴路線、設備餘量欄位和相關提示

#### Scenario: Snapshot lacks live telemetry metadata
- **WHEN** OpenSpoolMan 提供缺少即時遙測的快照
- **THEN** PrintLab SHALL 標示快照來源，並保留未知的設備狀態、更新時間及料重

#### Scenario: User prepares a print from a snapshot
- **WHEN** 列印流程需要即時設備狀態
- **THEN** PrintLab SHALL 依該交接流程使用適用的設備狀態來源

### Requirement: Link AMS slots to Spoolman inventory without changing stock
PrintLab SHALL treat OpenSpoolMan slot assignments as references to Spoolman spools and SHALL report ambiguous or duplicate references without mutating either service.

#### Scenario: Slot references an existing spool
- **WHEN** an OpenSpoolMan slot contains a Spoolman spool ID that resolves in the configured inventory
- **THEN** PrintLab displays the linked spool details including known `transmission_distance` and retains each service's source identity

#### Scenario: Multiple slots reference one spool
- **WHEN** the snapshot assigns the same Spoolman spool ID to more than one active slot
- **THEN** PrintLab surfaces the conflict for user review and does not alter assignments or inventory

### Requirement: 支援 H2C 區網直連即時遙測與槽位檢視
當未配置 OpenSpoolMan 與 Bambuddy（或明確選擇區網直連為遙測來源）且 H2C 區網憑據可用時，PrintLab SHALL 透過只讀 MQTTS 取得 H2C 即時遙測與供料槽狀態，並嚴格區分即時遙測與 OpenSpoolMan 快照之來源邊界。

#### Scenario: 解析 H2C 多機組 AMS、外掛虛擬槽與雙噴嘴遙測
- **WHEN** PrintLab 從 H2C 區網通道讀取即時設備狀態
- **THEN** 輸出結果 SHALL 標示來源為 `bambu_lan`、驗證 `ota` 模組序號一致，正確區分 `id < 16` 之雙活躍噴嘴與 `id >= 16` 之刀庫噴嘴，並正確展開 AMS 2 Pro（`0`/`1`）、單槽 AMS HT（`128`）與雙外掛虛擬槽（`254`/`255`），同時剝除標籤 UID 與模組序號等敏感識別碼

#### Scenario: 保留現有 OpenSpoolMan 與 Bambuddy 來源邊界不靜默切換
- **WHEN** 工作區已配置 `openspoolman_url` 或區網直連探測失敗
- **THEN** PrintLab SHALL 依既定來源邊界回傳 OpenSpoolMan 快照或 `offline` 失敗狀態，SHALL NOT 因區網憑據存在而覆蓋 OpenSpoolMan，亦 SHALL NOT 於區網連線失敗時靜默切換為 OpenSpoolMan 或 Bambuddy 資料
