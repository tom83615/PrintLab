# 官方 Bambu Studio 發送

首次使用先讀 `docs/PRINTING.md`，核對本機軟體版本、語言、機型、材料和發送助手的支援範圍。

## Diagnose before controlling windows

Run `printlab studio-bridge diagnose --project PROJECT --job JOB` for an offline compatibility check. It does not open Studio, connect to the printer, approve or send. A static match does not establish system permission or current device readiness. Existing receipts, send claims or holds must be resolved before another send.

The workbench and `printlab studio-bridge send --project PROJECT --job JOB` share the same helper. Without `--execute`, the CLI diagnoses only. With `--execute`, it uses the existing specific approval, fresh preflight, file binding and one-shot reservation. **Do not separately reserve the task before calling this helper**, because the helper owns that sequence. The helper still needs a supported graphical desktop and the user's system permissions; it is not a headless native network transport.

## Windows 手動送印（無 Bambuddy）

1. Agent 核對既有任務、切片及設備身份，準備官方 Studio 檔並完成批准與預檢。
2. 使用者在 Studio 開啟核對過的檔案，確認印表機、板型與材料後直接按「送出」。跳過 `submit --execute`、倒數和送印前回執。
3. 取得相符的 Studio 任務名稱與實際結果後，Agent 用 `printlab reconcile` 登記。結果不明先在 Studio 查明，避免重複送印。

## macOS 專用發送助手

1. 讀取任務交接、當前版本、已有派發回執與設備狀態。遇到未決任務先對賬。
2. 確認當前模型/切片與任務檔案一致；未確認的實際材料與清板保持未知，不作為逐項確認門檻。
3. 使用 `printlab studio-copy --help` 從未發送任務生成單盤官方發送包，儲存工具路徑和文件比對。
4. 使用者主動執行 `printlab approve`，將批准綁定具體文件與設備身份。
5. 用官方 Studio 開啟這份唯一任務名的包；由使用者主動決定是否點擊 Send。
6. `printlab submit` 預檢，通過後 `submit --execute` 預約同一個任務，Agent 在返回的有效視窗內點選一次發送。改用工作台發送助手或 `studio-bridge send --execute` 時，助手會處理預約，無須先執行 `submit --execute`。
7. `printlab reconcile` 讀回符合任務，另外核實實際出料和首層。超時或結果不明時先查詢設備。
8. 完成後登記實物回饋，下一盤需要重新取件清板。

工作台“待列印”頁通過專用 macOS 發送助手執行時，同樣使用這套文件綁定、批准、鎖與回執。首次使用者需要為自己的機器構建並授權發送助手。內置能力檢查根據實際環境返回可用範圍。
