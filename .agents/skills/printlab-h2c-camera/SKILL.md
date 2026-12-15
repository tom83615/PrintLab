---
name: printlab-h2c-camera
description: >-
  Bambu Lab H2C 只讀區網攝影機技能（RTSPS 埠 322）。用於團隊成員或 Agent 執行列印前自動熱床淨空檢查（含中後段與前段放大裁切、過暗與視角盲區警示）、拍攝首層／列印中／完印實體列印照並以不覆蓋時間戳另存至正式專案目錄，以及對攝影機串流執行只讀連線診斷時。
license: PolyForm Noncommercial 1.0.0; see the PrintLab repository LICENSE.md and NOTICE.txt.
---

# PrintLab · H2C 攝影機只讀檢查與實拍技能

本技能透過 [scripts/capture_h2c_camera.py](./scripts/capture_h2c_camera.py) 以 **100% 只讀 RTSPS（埠 `322`，`/streaming/live/1`，TLS + Digest Auth）** 連線 H2C 攝影機擷取即時關鍵影格並轉為 PNG，支援 **列印前自動熱床檢查** 與 **拍攝實體列印照**。

> 所有指令均在程式碼倉庫根目錄以既有虛擬環境執行（無須額外安裝套件）：
> `.\Runtime\venv\Scripts\python.exe .\.agents\skills\printlab-h2c-camera\scripts\capture_h2c_camera.py ...`
> 憑據與正式工作區自動對齊 `PRINTLAB_RUNTIME_ROOT`／`%LOCALAPPDATA%\PrintLab\production\Runtime\private\h2c-lan.json` 與 `workspace-path.txt`（或 `PRINTLAB_ROOT`）。

---

## 適用角色與安全紅線

1. **100% 只讀零控制**：腳本僅發送 RTSPS `DESCRIBE` / `SETUP` / `PLAY` / `TEARDOWN`，絕不發送開燈、移動、加熱、停止或送印等控制指令；**先檢查、再由列印流程決定是否核准送印**。
2. **秘鑰零外洩**：從受保護的本機憑據檔在記憶體讀取並拒絕符號連結；嚴禁將真實區網 `ip`、`access_code` 或機台序號寫入程式碼、參數、Git 檔案或貼入對話回覆。
3. **不覆蓋原圖**：所有輸出預設帶時間戳並拒絕覆寫既有檔案（包含伴隨裁切圖）；重拍一律保留新檔，不蓋掉歷史紀錄。
4. **低亮度與盲區誠實揭露**：`mean_luma < 25.0` 時會標示 `low_light_warning: true`，過暗畫面嚴禁硬判熱床乾淨；固定鏡頭視角皆有盲區，須於分析中如實說明。
5. **團隊分工與誠實展示**：
   - **Nora（產品經理）**：僅做規劃與指派，不可親自執行擷取或操作列印。
   - **Chloe / Leo 與實體驗收**：機箱內單一固定斜視角照片**不可**冒充 MakerWorld 所需之「3 張不同角度成品照」，亦**不可**僅憑鏡頭畫面宣告零件尺寸與配合驗收合格；交由 **Leo** 做去陰影／編修時須另存輸出（如 `MakerWorld/photo-edits/`），嚴禁覆蓋此腳本輸出的原圖。

---

## 快速指令速查（Windows）

執行任何新用法前可先以 `--help` 確認參數：

| 使用情境 | 指令 | 輸出位置與行為 |
| --- | --- | --- |
| **列印前自動熱床檢查** | `.\Runtime\venv\Scripts\python.exe .\.agents\skills\printlab-h2c-camera\scripts\capture_h2c_camera.py --mode bed-check` | 存於 `<runtime_root>\camera-checks\h2c-bed-check-<時間>-bed-check.png`，並產生中後段與前段兩張局部裁切 |
| **指定暫存檢查輸出路徑** | `.\Runtime\venv\Scripts\python.exe .\.agents\skills\printlab-h2c-camera\scripts\capture_h2c_camera.py --mode bed-check --output "<無重複的完整路徑>.png"` | 寫入指定 `.png`（含兩張裁切），目標已存在則拒絕覆寫 |
| **拍攝專案實拍照（驗收／首層／完印）** | `.\Runtime\venv\Scripts\python.exe .\.agents\skills\printlab-h2c-camera\scripts\capture_h2c_camera.py --mode photo --project <PID> --label <first-layer\|completed>` | 自動解析正式工作區專案目錄，存於 `<專案>\Review\camera-photos\`（僅原圖，不覆蓋） |
| **拍攝並存至專案預覽或上架參考區** | `.\Runtime\venv\Scripts\python.exe .\.agents\skills\printlab-h2c-camera\scripts\capture_h2c_camera.py --mode photo --project <PID> --subdir <preview\|makerworld> --label <標籤>` | 存於 `<專案>\Preview\camera-photos\` 或 `<專案>\MakerWorld\photos\` |
| **只讀攝影機連線探測（不抓圖、不寫檔）** | `.\Runtime\venv\Scripts\python.exe .\.agents\skills\printlab-h2c-camera\scripts\capture_h2c_camera.py --probe-only` | 僅做 RTSPS `DESCRIBE` 檢查 TLS、Digest 與 SDP |

---

## 工作流 A：列印前自動熱床檢查（`bed-check`）

於規劃切片或正式執行 [printlab-h2c-lan-print](../printlab-h2c-lan-print/SKILL.md) 送印前，依下列步驟自動驗證熱床：

1. **執行只讀擷取**：執行 `--mode bed-check`（依需求可加 `--project <PID> --subdir review --label pre-print` 保存至專案）。
2. **讀取主圖與裁切圖檢視**：務必以圖像讀取工具實際檢視 JSON 回傳的 `snapshot_path` 與 `crops`（中後段 `*-crop-center-back.png`、前段 `*-crop-front.png`），不可僅看文字 JSON 就推斷乾淨。
3. **檢查亮度旗標**：若 `low_light_warning: true`，立即停下來回報畫面過暗無法判斷，請使用者確認機箱燈開啟後重拍，不得猜測熱床狀態。
4. **依 4 項清單誠實判讀**：
   - **立體異物檢查**：是否有未取走的成品、脫落零件、工具、螺絲或大塊廢料。
   - **印痕／反光區分**：貼平紋理 PEI 的淡淡壓痕或頂燈帶狀顆粒反光不可誤報為立體殘料，但若難以區分超薄透明 PETG 殘膜與壓痕，須明確提醒使用者手感／目視複核。
   - **後緣與 Vortek 刀庫檢查**：確認後緣與右側 1–6 號刀庫前方板邊無卡料或異物擋住取換噴嘴路徑。
   - **盲區誠實揭露**：每次分析都須說明鏡頭斜角會切掉**熱床最前緣（含前緣 Purge 線與近門框角落）**與極細透明細絲，影像檢查為輔助證據，最終仍須結合使用者現場確認。
5. **結果決策**：
   - 若發現任何疑似未清除實體物件／條狀殘料 → **立即阻止進入 `approve` / `submit --execute`**，嵌入即時圖片並標出疑似位置回報使用者。
   - 若僅見已告知之低風險貼平印痕／反光且大面積淨空 → 附上圖片與盲區提示，通知可接續 [printlab-h2c-lan-print](../printlab-h2c-lan-print/SKILL.md) 進入核對與送印流程。

---

## 工作流 B：拍攝實體列印照（`photo`）

於觀察首層（`first-layer`）、中途換色／支撐檢查（`mid-print`）或列印結束記錄（`completed`）時使用：

1. **安全歸檔不覆蓋**：使用 `--mode photo --project <PID> --label <first-layer|mid-print|completed>`（預設寫入正式工作區該專案 `Review/camera-photos/`；需歸入上架資料夾參考可設 `--subdir makerworld`，但注意該檔不可覆蓋既有檔）。
2. **實際看圖並回饋狀態**：讀取產出的 `snapshot_path`，客觀回報看得出來的狀態（例如是否已出料成形、是否有明顯炒麵／嚴重翹邊／層移、料頭堆積），並在對話中以 Markdown 圖片語法嵌入絕對路徑供使用者檢視。
3. **遵守專案驗收與上架規範**：
   - 若用於 `MakerWorld/` 準備素材包，機箱單一固定視角照**不可**充當多角度 Model Gallery（使用者仍須另拍不同角度之清晰成品照）；若交由 **Leo** 去陰影或做展示裁切，必須另存於 `MakerWorld/photo-edits/`，保留此原圖。
   - 實體尺寸、組裝配合與強度仍須由使用者實際取件檢查後再透過 `printlab review` 登記通過。

---

## 常見異常排查

| 現象／錯誤 | 可能原因 | 處置方式 |
| --- | --- | --- |
| `Timed out`／連線被拒（Port `322`） | 印表機離線、與電腦不同網段，或機台端未開啟 `LAN Mode Liveview`／局域網串流 | 先用 `.\Harness\bin\printlab.ps1 lan status` 確認區網可達性，並請使用者在 H2C 螢幕核對開啟區網實時串流選項；隨後重跑 `--probe-only`。 |
| `RTSPS DESCRIBE failed with status 401` | `Runtime/private/h2c-lan.json` 的 `access_code` 與機台當前訪問碼不一致 | 請使用者於機台確認最新 LAN 訪問碼並更新受保護本機憑據檔後重試；勿將任何訪問碼貼入聊天或 Git。 |
| `low_light_warning: true`（畫面極暗） | 機箱照明燈關閉或環境光過暗 | 不做乾淨結論，請使用者開啟機箱燈後重新拍攝一張新時間戳照片。 |
| `All local H.264 decoders failed` | 未找到 Bambu Studio DLL（`avcodec-61.dll` 等）、PATH `ffmpeg` 或 Blender 5.2 | 請 **Mike（工作流設計師）** 檢查本機 Bambu Studio 安裝路徑或可執行解碼器環境（腳本絕不透過命令列參數外洩 RTSPS URL／憑據）。 |
| `Refusing to overwrite existing snapshot` | 同秒重複檔名或 `--output` 指向已存在檔案 | 更換具體 `--label` 或新檔名重新執行，絕不強蓋原圖。 |
