# Tasks

## 1. OpenSpec 規格與設計確認

- [x] 1.1 建立 `add-h2c-camera-skill` change（`proposal.md`、`design.md`、`specs/h2c-camera-capture/spec.md`、`tasks.md`），並以 `openspec validate "add-h2c-camera-skill" --strict` 驗證通過。

## 2. 只讀 H2C 攝影機擷取與解碼輔助腳本

- [x] 2.1 建立 `.agents/skills/printlab-h2c-camera/scripts/capture_h2c_camera.py`：實作純標準庫 RTSPS `322` TLS + Digest Auth、RFC 6184 H.264 RTP 解封裝（Single NAL / STAP-A / FU-A / 同時間戳多 slice IDR / 遺失封包捨棄）、Bambu Studio FFmpeg 7 DLL 解碼（含 `AVPacket`/`AVFrame` ABI 檢查與 `ffmpeg` stdin / Blender 5.2 備援）、`ip`/`access_code`/`serial` 全量脫敏與拒絕符號連結憑據、工作區／專案安全路徑解析與防覆寫另存、`bed-check` 局部裁切及 `low_light_warning`。

## 3. 團隊共用技能與既有入口導向

- [x] 3.1 建立 `.agents/skills/printlab-h2c-camera/SKILL.md`：包含 YAML frontmatter、角色邊界與紅線、快速指令表、工作流 A（列印前自動熱床檢查＋低亮度／盲區誠實判讀）與工作流 B（拍攝首層／完印實體列印照＋寫入專案目錄＋誠實展示限制），並附常駐排障說明。
- [x] 3.2 更新 `.agents/skills/printlab-h2c-lan-print/SKILL.md` 與 `.agents/skills/printlab/SKILL.md`，加入指向 `../printlab-h2c-camera/SKILL.md` 的導向連結。

## 4. 離線與 Mock 單元測試及只讀實機冒煙測試

- [x] 4.1 建立 `Harness/tests/test_h2c_camera_skill.py`（Digest Auth、穿插幀 `BufferedRTSPReader`、Single NAL/STAP-A/FU-A/多 slice/跳號丟棄、`sprop-parameter-sets` 備援、Mock RTSPS 流程與脫敏、路徑防覆寫／外部工作區解析／非法 label 阻擋、裁切與低亮度旗標、`SKILL.md` 結構驗證）。
- [x] 4.2 執行 `pytest Harness/tests/test_h2c_camera_skill.py Harness/tests/test_bambu_lan.py Harness/tests/test_onboarding_cli.py Harness/tests/test_public_setup.py -v` 確認全數通過。
- [x] 4.3 執行只讀實機冒煙測試（`--probe-only` 與輸出至對話 `scratch/` 之 `--mode bed-check`），驗證實際連接與解碼結果並確認無任何機密出現在輸出與倉庫中。

## 5. 驗收清理、OpenSpec 封存與 Git 提交

- [x] 5.1 掃描本次所有新增與修改檔案確認零真實 `ip`、`access_code` 或機台序號。
- [x] 5.2 勾選所有任務後執行 `openspec archive "add-h2c-camera-skill" --yes`，重跑測試與機密檢查並單一乾淨 commit 至 `tom83615` 分支（不含無關檔案）。
