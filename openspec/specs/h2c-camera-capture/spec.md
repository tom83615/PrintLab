# h2c-camera-capture Specification

## Purpose

TBD - created by archiving change add-h2c-camera-skill. Update Purpose after archive.

## Requirements

### Requirement: Read-only H2C RTSPS single-frame capture without printer control
H2C 攝影機技能與輔助腳本 SHALL 僅透過只讀 RTSPS（埠 `322`，`/streaming/live/1`，TLS + Digest 認證）連線與擷取單張 H.264 關鍵影格，SHALL NOT 發送任何燈光切換、軸移動、加熱、進退料或列印控制指令，且 `--probe-only` 模式 SHALL 在 `DESCRIBE` 驗證後立即結束而不拉取影像串流或寫入影像檔。

#### Scenario: 只讀探測僅執行 RTSPS DESCRIBE
- **WHEN** 使用者或 Agent 以 `--probe-only` 執行擷取腳本
- **THEN** 腳本 SHALL 完成 TLS 連線、Digest `DESCRIBE` 與 SDP 媒體資訊解析後即關閉連線，並回報 `ok: true`、`readonly: true`，且不產出任何影像檔案

#### Scenario: 解封裝並組裝完整 IDR 關鍵影格
- **WHEN** 透過 `SETUP`（`RTP/AVP/TCP;unicast;interleaved=0-1`）與 `PLAY` 接收 RTSPS TCP interleaved 封包
- **THEN** 腳本 SHALL 支援 Single NAL、STAP-A 與 FU-A 重組、收集同一 RTP 時間戳之完整 IDR slices、於序號跳號時捨棄殘缺影格重收，並在完成單張關鍵影格擷取後立即執行 `TEARDOWN` 與關閉連線

### Requirement: Credential redaction and non-overwrite photo persistence
H2C 攝影機技能與腳本 SHALL 僅從本機受保護私密憑據檔（拒絕符號連結）在記憶體內讀取 `ip`、`access_code` 與 `serial`，絕不透過外部行程命令列參數或公開輸出洩漏任何敏感值；任何擷取輸出的影像檔皆 MUST 包含保護規則且拒絕覆寫既有檔案。

#### Scenario: 輸出、錯誤與路徑絕不含秘鑰或真實序號
- **WHEN** 執行 `--probe-only`、正常擷取或因網路／認證／解碼發生例外失敗
- **THEN** 所有輸出 JSON、例外訊息與暫存日誌 SHALL 經過脫敏處理，完全不包含真實區網 IP、`access_code` 與機台序號

#### Scenario: 目標影像檔已存在時拒絕覆寫
- **WHEN** 透過 `--output` 或自動命名目標路徑寫入 PNG，而該目標檔案（或伴隨裁切檔）已存在於磁碟
- **THEN** 腳本 SHALL 拒絕覆寫既有檔案並以非零結束碼中止，保留既有原圖完整無損

### Requirement: Automated pre-print bed check crops and low-light or blind-spot disclosure
在 `bed-check` 模式下，技能與腳本 SHALL 同步提供完整即時原圖與局部放大裁切（熱床中後段及前緣區域），計算平均亮度以偵測過暗環境，且技能指引 MUST 要求操作者與 Agent 在讀取影像後誠實揭露視角盲區，不得因畫面昏暗或僅見部分區域而誤判熱床淨空。

#### Scenario: 列印前檢查產生原圖、裁切圖與亮度警示
- **WHEN** 以 `--mode bed-check` 完成 H2C 熱床快照解碼
- **THEN** 輸出結果 SHALL 包含主圖 `snapshot_path`、兩張對應熱床局部裁切路徑（中後段與前段）、`mean_luma`、當平均亮度低於 `25.0` 時為 `true` 之 `low_light_warning`，以及結構化 `camera_blind_spots` 說明

### Requirement: Project-scoped physical print photo capture
在 `photo` 模式並搭配 `--project <PID>` 時，腳本 SHALL 自動解析現行正式 `workspace_root`（優先順序：`PRINTLAB_ROOT` → 本機 `workspace-path.txt` → 倉庫根目錄）並依 `--subdir` 寫入該專案之 `Review/camera-photos/`、`Preview/camera-photos/` 或 `MakerWorld/photos/`，確保檔名含時間戳與安全標籤且不建立第二份專案庫；技能指引亦 MUST 禁止以單一機箱視角照冒充多角度 MakerWorld 實物相簿或單憑鏡頭判定零件尺寸驗收。

#### Scenario: 依外部正式工作區與 --subdir 寫入專案實拍照
- **WHEN** 使用者執行 `--mode photo --project P001 --label first-layer --subdir review`
- **THEN** 腳本 SHALL 解析實際 `workspace_root` 對應之 `P001` 專案目錄，並將含時間戳與 `first-layer` 標籤之原圖另存至該專案 `Review/camera-photos/` 下（預設不產生裁切圖）

#### Scenario: 拒絕非法專案與非法標籤路徑穿越
- **WHEN** `--label` 含路徑分隔字元或 `..`，或 `--project` 不存在於目前工作區
- **THEN** 腳本 SHALL 在寫入磁碟前拒絕執行並回傳結構化錯誤
