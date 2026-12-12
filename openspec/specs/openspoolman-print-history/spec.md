# openspoolman-print-history Specification

## Purpose

讓使用 OpenSpoolMan 的使用者直接在 PrintLab 查看來源已記錄的列印，辨識記錄所屬的服務及可確認的資訊。

## Requirements

### Requirement: 顯示 OpenSpoolMan 的列印記錄

已設定 OpenSpoolMan 且未設定 Bambuddy 印表機時，PrintLab SHALL 以唯讀方式讀取 OpenSpoolMan 的歷史頁，並在列印歷史與圖冊顯示記錄、標示來源及保留設備結果未知的狀態。列印歷史 SHALL 顯示來源連結。

#### Scenario: 來源回傳可辨識的記錄

- **WHEN** 歷史頁包含可辨識的列印卡片
- **THEN** PrintLab 按記錄時間由新到舊顯示檔名與日期，列印歷史另顯示記錄編號及來源提供的類型

#### Scenario: 來源歷史是空的

- **WHEN** OpenSpoolMan 回傳有效的空白歷史頁
- **THEN** PrintLab 顯示零筆記錄

#### Scenario: 來源中斷或頁面格式無法辨識

- **WHEN** PrintLab 無法讀取或解析已設定來源的頁面
- **THEN** PrintLab 標示同步失敗，並在有同一來源快照時顯示其上次成功的記錄

#### Scenario: Bambuddy 印表機已設定

- **WHEN** 已設定 Bambuddy 印表機
- **THEN** 列印歷史維持現有的 Bambuddy 資料來源與行為

### Requirement: 顯示 OpenSpoolMan 圖冊預覽

PrintLab SHALL 使用各筆 OpenSpoolMan 歷史卡片內提供的圖片作為相應紀錄的圖冊預覽。

#### Scenario: 來源卡片有列印圖片

- **WHEN** 編號卡片包含可辨識的列印圖片路徑
- **THEN** 圖冊為相應紀錄顯示該圖片

#### Scenario: 來源卡片缺少列印圖片

- **WHEN** 編號卡片缺少可辨識的列印圖片路徑
- **THEN** PrintLab 保留紀錄並顯示既有佔位提示

### Requirement: 省略 OpenSpoolMan 卡片的結果欄位

PrintLab SHALL 省略列印歷史頁中 OpenSpoolMan 卡片的結果欄位。

#### Scenario: 顯示 OpenSpoolMan 歷史卡片

- **WHEN** 使用者查看列印歷史頁上的 OpenSpoolMan 記錄
- **THEN** 記錄卡片顯示檔名、時間和記錄資訊，並省略結果欄位
