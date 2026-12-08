# Design

## Context

正式環境的 OpenSpoolMan 歷史頁使用一筆一張的 HTML 卡片。PrintLab 的歷史頁及圖冊共用 `/api/history`。

## Goals / Non-Goals

**Goals**

- 從已設定的來源讀取檔名、記錄時間、記錄編號與類型。
- 在來源暫時中斷時沿用同一來源的最近成功快照。

**Non-Goals**

- 帳號舊歷史、模型檔匯入、設備結果判定、用料扣減及列印控制。

## Decisions

- 已設定 Bambuddy 印表機時維持現行歷史路徑。其餘情形從 OpenSpoolMan 的 `/print_history` 讀取，沿用既有 HTTP 與憑證驗證設定。
- 只取所需欄位，保留來源未提供時區的時間。OpenSpoolMan 記錄的結果保持待核對。
- 快照另存於 Runtime，並以來源網址核對是否可沿用。空頁與不支援的頁面使用不同狀態。

## Risks / Trade-offs

- HTML 版型變更可能使解析失敗。此時標示同步失敗並保留來源連結與同一來源的上次成功快照。
