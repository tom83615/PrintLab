## ADDED Requirements

### Requirement: 顯示 OpenSpoolMan 圖冊預覽

PrintLab SHALL 使用各筆 OpenSpoolMan 歷史卡片內提供的圖片作為相應紀錄的圖冊預覽。

#### Scenario: 來源卡片有列印圖片

- **WHEN** 編號卡片包含可辨識的列印圖片路徑
- **THEN** 圖冊為相應紀錄顯示該圖片

#### Scenario: 來源卡片缺少列印圖片

- **WHEN** 編號卡片缺少可辨識的列印圖片路徑
- **THEN** PrintLab 保留紀錄並顯示既有佔位提示
