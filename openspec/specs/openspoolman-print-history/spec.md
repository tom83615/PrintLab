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
