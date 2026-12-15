# Proposal

## Why

PrintLab 團隊目前已可透過 `bambu_lan` 直連通道進行 H2C 狀態查詢與經批准後單次送印，但在每次送印前仍缺乏自動透過機台即時攝影機確認熱床淨空的標準工具與指引，於首層／完印階段也缺少統一的「不覆蓋時間戳另存＋寫入正式專案目錄」實拍留存流程。先前已實測確認 H2C 區網 RTSPS（埠 `322`，`/streaming/live/1`）支援 TLS + LIVE555 Digest 認證與 `1680x1080` H.264 關鍵影格擷取，並可使用既有本機 Bambu Studio FFmpeg 7 DLL（`avcodec-61.dll` / `avutil-59.dll` / `swscale-8.dll`）直接解碼為 PNG。因此需要以正式技能與可重用輔助腳本將此能力標準化供全團隊使用。

## What Changes

- 新增團隊共用技能 `.agents/skills/printlab-h2c-camera/`：
  - `SKILL.md`：定義「列印前自動熱床檢查（`bed-check`）」與「拍攝實體列印照（`photo`）」雙工作流、團隊角色邊界、盲區／低亮度誠實揭露規範與排障指引。
  - `scripts/capture_h2c_camera.py`：純 Python 標準庫 + `PIL` 之 100% 只讀 RTSPS 單幀擷取與解碼工具（支援 `--mode {bed-check,photo}`、`--project <PID>`、`--subdir {review,preview,makerworld}`、`--label <slug>`、`--output <path>`、`--crops/--no-crops`、`--probe-only`、`--timeout`、`--creds`）。
- 新增 `Harness/tests/test_h2c_camera_skill.py` 離線與 mock 單元測試（無真實憑據、無網路連線、無符號連結）。
- 更新 `.agents/skills/printlab-h2c-lan-print/SKILL.md` 與 `.agents/skills/printlab/SKILL.md` 加入 `printlab-h2c-camera` 導向連結。
- **不在本變更範圍內**：任何印表機控制指令（開燈、移動、加熱、停止或送印）、AI 修圖或除陰影編修、改動 `Harness/printlab/` 核心派送邏輯、新增第三方 Python 套件安裝。

## Capabilities

### New Capabilities

- `h2c-camera-capture`：規定 H2C 攝影機 RTSPS（埠 `322`）只讀單幀擷取、憑據脫敏與拒絕符號連結、不覆蓋既有檔案之時間戳持久化、列印前熱床檢查雙區域裁切與低亮度／盲區揭露，以及寫入外部正式專案目錄的實體照留存行為。

### Modified Capabilities

<!-- 無須修改既有主規格；既定列印與遙測邊界維持不變。 -->

## Impact

- 新增規格：`openspec/specs/h2c-camera-capture/spec.md`。
- 新增技能與輔助腳本：`.agents/skills/printlab-h2c-camera/SKILL.md`、`.agents/skills/printlab-h2c-camera/scripts/capture_h2c_camera.py`。
- 更新既有技能連結：`.agents/skills/printlab-h2c-lan-print/SKILL.md`、`.agents/skills/printlab/SKILL.md`。
- 新增測試：`Harness/tests/test_h2c_camera_skill.py`。
- 外部依賴：零新增第三方套件；沿用 Python 標準庫、`PIL`（已安裝）與本機既有 Bambu Studio FFmpeg 7 DLL（`ffmpeg` stdin pipe 與 Blender 5.2 作為純解碼備援）。
