# Design

## Context

- H2C 在區網開啟實時串流後，透過 TLS 包裝的 RTSP（port `322`，LIVE555 Streaming Media，`rtsps://<LAN_IP>:322/streaming/live/1`）提供 1080p H.264 串流；實測 `DESCRIBE`、`SETUP` 與 `PLAY` 採 Digest 認證，影像實測解析度為 `1680x1080`。
- 執行環境 `Runtime/venv/Scripts/python.exe` 未安裝 `cv2` 或 `av`，也未預裝帶 H.264 解碼器的通用 `ffmpeg` CLI，但系統既有 `D:\Program Files\Bambu Studio` 隨附 `avcodec-61.dll`、`avutil-59.dll` 與 `swscale-8.dll`（並可搭配 `PIL` 轉出 PNG 與裁切）。
- 本機 H2C 憑據保存於受保護之 `%LOCALAPPDATA%\PrintLab\production\Runtime\private\h2c-lan.json`（或 `PRINTLAB_RUNTIME_ROOT` 下對應路徑），正式作品資料空間透過 `%LOCALAPPDATA%\PrintLab\production\workspace-path.txt`（或 `PRINTLAB_ROOT`）解析。

## Goals / Non-Goals

- **Goals**：
  1. 以 100% 只讀、無外部行程傳參憑據的方式安全擷取單張即時關鍵影格。
  2. 提供 `bed-check`（熱床原圖＋中後段／前段局部裁切＋平均亮度評估）與 `photo`（時間戳另存＋寫入正式專案目錄且拒絕覆寫）兩種一鍵模式。
  3. 嚴格落實秘鑰與序號脫敏，並將可執行腳本的解析／解封裝／防覆寫／裁切邏輯納入 `pytest` 離線與 mock 測試。
- **Non-Goals**：
  1. 不發送 MQTTS 控制指令（包含燈光切換或軸移動）。
  2. 不執行「單張照片判定零件尺寸合格」或「以單一機箱固定視角冒充 MakerWorld 多角度成品相簿」。

## Decisions

### 1. 純 Python 標準庫 RTSPS + RFC 6184 H.264 解封裝
- 僅依序發送 `DESCRIBE`、`SETUP`（`RTP/AVP/TCP;unicast;interleaved=0-1`）、`PLAY` 與 `TEARDOWN`。
- 每次針對不同 RTSP method 重新計算 Digest `HA2`（`MD5(method:uri)`），若遇 `401` 附新 `nonce` 則就地更新一次並重送該只讀指令。
- `BufferedRTSPReader` 妥善處理 TCP 串流中穿插的文字 RTSP 回應與 `0x24` (`$`) interleaved binary frame；只抽取 channel `0` 的 RTP video 封包。
- 依 RFC 6184 支援 Single NAL (`1..23`)、STAP-A (`24`) 與 FU-A (`28`) 分片重組，追蹤 RTP `seq` 連續性（遇跳號即捨棄殘缺片並等待下一個完整 IDR），同時解析 SDP `sprop-parameter-sets` 作為 `SPS`/`PPS` 備援，並為同一 `rtp_ts` 收集完整 IDR slices 后立即結束與 `TEARDOWN`。

### 2. 三層本機解碼備援且不外傳憑據
- 所有中繼 `.h264` Annex-B 檔案僅寫入系統 `tempfile.TemporaryDirectory`，函式離開即清除，不留垃圾檔案在工作區或倉庫。
- **第一順位**：透過 `ctypes` 載入 Bambu Studio 內建 `avcodec-61.dll`、`avutil-59.dll`、`swscale-8.dll`；寫入封包前先驗證 `av_new_packet` 後 `AVPacket.data != 0` 與 `AVPacket.size == len(annexb)`，解碼後再檢查 `AVFrame.width > 0`、`height > 0` 與有效 `format`。
- **第二順位**：系統 PATH `ffmpeg` 若存在，僅透過 `stdin` pipe 傳入裸 H.264 位元流（`pipe:0` → PNG），絕不傳遞 `rtsps://` URL 或憑據。
- **第三順位**：Blender 5.2 VSE 背景渲染備援。

### 3. 輸出目錄解析、防覆寫與影像判讀輔助
- **工作區與 Runtime 解析**：比對 `PrintLab` 現有規則，依次檢查 `PRINTLAB_RUNTIME_ROOT`、`%LOCALAPPDATA%\PrintLab\production\Runtime`（paired with `workspace-path.txt`）與倉庫根目錄；`workspace_root` 則依次檢查 `PRINTLAB_ROOT`、`workspace-path.txt` 與倉庫根目錄。
- **路徑安全**：`--label` 嚴格限制 `[A-Za-z0-9._-]+`、`--project` 僅匹配外部或倉庫 `Project/` 下存在之單一合法專案資料夾；檔名預設包含當地＋UTC 時間戳與標籤；若任何目標主檔或裁切檔已存在即報錯拒絕覆寫（`FileExistsError` / non-zero exit），確保原圖與歷史紀錄不被蓋掉。
- **預設路徑**：
  - `--mode bed-check`：若未給 `--project` 或 `--output`，寫入 `<runtime_root>/camera-checks/h2c-bed-check-<timestamp>-<label>.png`，並產出兩張對應裁切 `*-crop-center-back.png` 與 `*-crop-front.png`。
  - `--mode photo --project <PID>`：依 `--subdir`（預設 `review`）寫入 `<project_dir>/Review/camera-photos/`、`Preview/camera-photos/` 或 `MakerWorld/photos/`（`photo` 模式預設 `--no-crops`）。
- **低亮度警示**：計算灰階平均亮度 `mean_luma`，若 `< 25.0` 將 `low_light_warning` 設為 `true`，提醒使用者與 Agent 不得在過暗畫面強行宣稱熱床乾淨。

### 4. 秘鑰零外洩原則
- `load_credentials()` 檢查檔案非符號連結且含 `model == H2C`、`ip`、`access_code`、`serial`。
- 所有回傳 JSON、stdout/stderr 與例外訊息皆經 `redact_secrets(text, (ip, access_code, serial))` 清洗，確保不出現敏感字面值。
