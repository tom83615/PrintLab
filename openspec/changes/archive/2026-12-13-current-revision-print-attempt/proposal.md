## Why
專案切換模型版本後，舊版的列印批准仍可能出現在頁首。
## What Changes
- 將預設當前列印任務限定於專案當前版本。
- 保留歷史任務與明確指定的確認卡。
## Capabilities
### Modified Capabilities
- `print-dispatch`：當前任務與模型版本一致。
## Impact
專案詳細資料與預設確認卡共用選取邏輯。既有紀錄無須遷移。
