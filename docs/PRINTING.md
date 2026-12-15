# 列印能力與首次驗證

## 首版的設備適配

PrintLab 工作台可在未連接設備時啟動。接入 Bambuddy 後提供狀態、材料與列印歷史。本候選版已擴展官方模板解析與離線切片檢查，A1、A1 mini、P1S、X1 Carbon 的 0.4 mm PLA 官方切片與獨立文件檢查已在 Mac 執行通過。相應硬體發送仍待現場驗證。

| 路線 | 當前範圍 |
| --- | --- |
| H2C 區網直連（`bambu_lan`，純 Python 標準庫） | 免 Bambuddy，透過本機 `Runtime/private/h2c-lan.json` 以 Implicit FTPS `990` + MQTTS `8883` 提供只讀遙測／耗材槽位檢查（`lan status`/`probe`）、雙重離線預檢（`lan check`）、經批准單次送印與精確 `reconcile`（需機台開啟 Developer Mode；保留 Windows 官方 Studio 手動路線為備援）。團隊快速作業流程見 [H2C 列印技能](../.agents/skills/printlab-h2c-lan-print/SKILL.md)。 |
| 官方 Studio，由 Codex 操作介面 | Agent 開啟具體切片包，核對機型、板型、材料與發送選項，使用 PrintLab 的批准與單次預約記錄，點選一次發送後讀回設備。需要當前 Codex 具備桌面控制能力。 |
| Windows 官方 Studio 手動送印 | 無需 Bambuddy。Agent 核對綁定的印表機與切片，使用者在 Studio 直接按「送出」。取得相符的 Studio 任務名稱及結果後再對帳。 |
| 工作台按鈕呼叫本機發送助手 | 中文 Studio 02.08.02.61、X2D、0.4 mm、單主料 PLA/PETG、AMS、紋理 PEI、單盤。需要 macOS 14+、使用者登入且桌面解鎖、輔助功能與螢幕讀取權限。 |
| 工作台按鈕呼叫 Bambuddy 佇列 | Mac/Windows 共用 HTTP 發送程式碼，當前接入 A1、A1 mini、P1S、X1 Carbon 的 AMS 路線。需綁定 `bambuddy_queue`、讀回正確機型、可用儲存卡、IDLE 與具體材料；文件、排隊、啟動及異常對賬使用原任務記錄。軟體模擬已通過，實際設備接受與首層待現場驗證。 |
| 歷史原生 MCP 發送 | 發佈首版未提供可執行客戶端。來源和獨立安裝邊界見 DEPENDENCIES.md。 |

## 獨立離線檢查

安裝程序獨立下載 bambu-printer-mcp 1.1.99。工作台及官方 Studio 的預檢使用公開 MCP 文件檢查介面核對相同 SHA-256 與盤號。PrintLab 也會核對官方模板、載料及溫度指令。送印前仍須依所選路線檢查實際設備狀態。

## 準備一次具體列印

1. Codex 根據當前版本、選定材料、板型、噴嘴和機器生成切片包，儲存模型和切片 SHA。
   - H2C 已安裝 FTS 時，可依使用者偏好以左噴嘴較大的列印空間規劃設計與切片。
2. 交付切片檔，展示真實模型、關鍵尺寸、分盤、材料映射、預計耗時與用量。到此等待使用者回饋，省略建立回執及送印。使用者明確要求列印時再繼續下列步驟。
3. 使用者以 approve/啟動/Studio Send 主動開始該任務；不要求額外列印授權或清板確認事件。批准有效期仍為 30 分鐘。
4. 使用 `printlab approve --help`、`printlab submit --help` 確認當前參數。Windows 官方 Studio 手動路線預檢後直接在 Studio 送出。由 PrintLab 執行的發送路線則使用 `--execute`。
   - H2C 區網直連（`bambu_lan`）須先執行只讀 `printlab lan check` 完成雙重離線稽核與遙測／FTPS 防重名檢查，再行核准與單次 `submit --execute`；完整指令與排查見 [printlab-h2c-lan-print](../.agents/skills/printlab-h2c-lan-print/SKILL.md)。
5. 發送後使用任務 ID 讀回設備，核對實際出料和首層，再等待完成與實物檢查。出現超時或回執不明時先對賬。

## 設定工作台發送助手

在倉庫根目錄執行以下命令。`build` 將專用助手安裝到本機 `/Applications`，需要 Swift 命令列工具及相應目錄寫入權限。

```bash
./Harness/bin/printlab studio-bridge build
./Harness/bin/printlab studio-bridge capability
```

使用者選擇啟用系統權限後，再執行 `./Harness/bin/printlab studio-bridge permissions`，按 macOS 提示授予專用助手權限。隨後重跑 `capability` 檢查實際狀態。`Runtime/config.json` 的 `studio_printer_name` 必須與 Studio 設備名一致。Agent 應讀取視窗中的準確名稱，並核對 Studio 所選設備與目標設備的序列號。Bambuddy 中的別名可能不同，不能直接代填。缺少名稱時，`capability` 會報告設定缺項。

任務超出支援範圍時，按具體提示核對並使用官方 Studio 介面工作流。首次設定完成後，使用者仍需對實際設備、材料與列印結果進行驗證。

### Windows without Bambuddy

先在 Studio 設備頁核對印表機名稱、機型和序號，再讀本機設定哈希並綁定身份。此設定只記錄目標身份，不修改 Handy、Bambu Cloud 或 Studio 登入。

```powershell
.\Harness\bin\printlab.ps1 workspace connection
.\Harness\bin\printlab.ps1 workspace studio-device --name 'Studio 顯示名稱' --model 'Bambu Lab H2C' --serial 'Studio 顯示的序號' --expect-sha '上一步返回的 SHA256'
```

Agent 以 `approve` 綁定任務檔案與印表機身份，並完成預檢。使用者在 Studio 開啟已核對的檔案，確認印表機、板型和材料後直接按「送出」。此路線跳過 `submit --execute`、限時預約和送印前回執。Studio 若顯示設備離線、忙碌、故障或等待清板，處理後再送印。

沒有 Bambuddy 遙測時，`reconcile` 不會查詢印表機，也不會重送。使用者觀察到這個確切任務後，可記錄結果：

```powershell
.\Harness\bin\printlab.ps1 reconcile 專案ID 作業ID --outcome completed --task-name '作業ID.gcode' --evidence '在 Studio/設備畫面觀察到此任務完成' --source '觀察位置與日期'
```

可用結果為 `printing`、`completed`、`failed` 或 `cancelled`。完成只會進入待實物檢查，不代表實物已驗收。任務結果不明時不要再送一次。

## 遠程使用

預設服務僅監聽本機 127.0.0.1。需要私人遠程訪問時，可自行設定 Tailscale 並把自己的地址寫入 `tailscale_ip`，再重啟服務。本機已登入、未鎖屏與實體清板條件仍適用。請在可信私人網路使用工作台，連接規則在 `Harness/serve.py` 中。

連接模式與手機/電腦/Agent 的具體路徑見 [連接與控制指南](CONNECTIONS.md)。

## 設定跨平臺佇列路線

先使用 `workspace profiles --model 機型` 找到實際官方預設，解析機型、工藝和材料設定後切片。材料與 AMS 槽位的對應作為任務資料保存。

準備佇列任務時明確設定 `mapping.transport` 為 `bambuddy_queue`。已有官方 Studio 包保留其綁定，轉換通道時重新準備任務和具體批准。Bambuddy 寫入憑據需能上傳文件、維護佇列並啟動任務。工作台按鈕執行同一 `submit`，先上傳、讀回唯一佇列項，再發送一次啟動請求。超時保留回執並對賬。

設備報告 IDLE、儲存卡可用僅證明當前前提。簽名或韌體拒絕須依據實際返回診斷，首次現場驗收記錄韌體、網路模式、任務、材料和精確設備讀回。

機型證據見 [支援範圍](MACHINE_SUPPORT.md)，異常處理見 [排障與經驗接續](TROUBLESHOOTING.md)。

如果冷啟動後的設備卡暫時只顯示 `X2D 0.4mm`，助手會在任務名和設備名一致時重新整理一次設備卡，然後重新核對完整的雙噴嘴資訊、料位和列印選項。重新整理後仍不符合會返回錯誤。錯誤設備、錯誤任務和遮擋視窗的系統提示均需先處理。

助手通過本次請求獨有的回執確認執行結果。缺少回執、啟動異常或發送結果未知時，先核對設備和工作台記錄。未知的發送結果保留在記錄中，禁止自動再次發送。
