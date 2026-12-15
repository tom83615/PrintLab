# Spec Delta

## ADDED Requirements

### Requirement: 支援 H2C 區網直連即時遙測與槽位檢視
當未配置 OpenSpoolMan 與 Bambuddy（或明確選擇區網直連為遙測來源）且 H2C 區網憑據可用時，PrintLab SHALL 透過只讀 MQTTS 取得 H2C 即時遙測與供料槽狀態，並嚴格區分即時遙測與 OpenSpoolMan 快照之來源邊界。

#### Scenario: 解析 H2C 多機組 AMS、外掛虛擬槽與雙噴嘴遙測
- **WHEN** PrintLab 從 H2C 區網通道讀取即時設備狀態
- **THEN** 輸出結果 SHALL 標示來源為 `bambu_lan`、驗證 `ota` 模組序號一致，正確區分 `id < 16` 之雙活躍噴嘴與 `id >= 16` 之刀庫噴嘴，並正確展開 AMS 2 Pro（`0`/`1`）、單槽 AMS HT（`128`）與雙外掛虛擬槽（`254`/`255`），同時剝除標籤 UID 與模組序號等敏感識別碼

#### Scenario: 保留現有 OpenSpoolMan 與 Bambuddy 來源邊界不靜默切換
- **WHEN** 工作區已配置 `openspoolman_url` 或區網直連探測失敗
- **THEN** PrintLab SHALL 依既定來源邊界回傳 OpenSpoolMan 快照或 `offline` 失敗狀態，SHALL NOT 因區網憑據存在而覆蓋 OpenSpoolMan，亦 SHALL NOT 於區網連線失敗時靜默切換為 OpenSpoolMan 或 Bambuddy 資料
