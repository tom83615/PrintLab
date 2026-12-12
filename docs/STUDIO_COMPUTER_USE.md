# Codex 找不到 Studio 窗口時怎麼辦

## 這次修了什麼

[Issue #7](https://github.com/AFangTeam/PrintLab/issues/7) 來自 MacBook Air M1 / macOS 15.6.1、中文 Studio 02.08.02.61、A1 0.4 mm、PLA、無 AMS / Ext。`noWindowsAvailable` 由 Codex Computer Use 返回；當時沒有調用 PrintLab 發送助手。CLI 和人工界面切片成功。報告中的組合調用不足以確定底層哪一步失敗，後來鎖屏也不能解釋此前錯誤。

**v0.4.2 增加独立的 Mac Studio 窗口控制入口，后续版本继续加固。** Codex 可以调用 PrintLab 自己的助手读取窗口、恢复指定窗口、打开已有切片和发送准备页，不必一直重试发生故障的 Computer Use 调用。助手已修复 `/private/tmp` IPC 路径误判、改用按窗口身份截图并在点击前检查前台/位置/遮挡；后续加固还补充了 `windows` 只读诊断字段（`ax_ok`、`ax_error`、`hidden`、`visible_windows`）、隐藏窗口恢复（`unhide` + AX 前台激活）、`open-file` 等待“载入中...”弹窗结束并兼容新版 Studio（已在 `02.09.02.62` 验证离线切片与预览窗口读取）、更快的原生 RGBA 绿色按钮像素扫描以及对带图标前缀 OCR 文本（如 `～｜打印单盘`）的严格受限识别。超时保留回执，绝不自动重发。

這不是 Codex 引擎補丁，也不代表已在報告者的 M1 上驗證通過。v0.4.1 只有 Windows 修復，不能用它驗證本次新增能力。沒有證據要求升級或降級 Studio。

## 先判斷是否需要操作窗口

發送打印優先按 [默認發送路線](PRINTING.md#默認發送路線與後備方案) 評估 Bambuddy。適配和授權齊全時，直接通過 PrintLab 隊列發送，無需修復窗口才能發送。用戶拒絕授權、本版未適配或發送前檢查失敗時，再接續本頁的 Studio 後備方案。結果不明先對帳，不能把窗口故障當作換通道重發的理由。

報告者的 A1 / Ext 尚不在本版隊列適配範圍。可以直接在 Studio 複用已有切片完成當前打印。只有需要新增窗口助手時才升級，不讓用戶為了繼續打印長時間 debug。

## 最少操作

让 Codex 按 [更新指南](UPGRADING.md) 升级到最新版 PrintLab，保留工程、配置、材料和旧任务。然后在新版工作空间执行：

```bash
./Harness/bin/printlab studio-bridge build
./Harness/bin/printlab studio-bridge windows
```

構建需要 macOS 14+ 和 Apple Swift 編譯工具。若缺少工具，由 Codex 按系統提示處理；構建成功不等於系統權限已授予。只有 `windows` 顯示權限缺失時才執行 `studio-bridge permissions`，按系統要求給 **PrintLab发送助手** 授予輔助功能和屏幕讀取權限，再重跑 `windows`。不要刪除 TCC 數據或給其他程序反覆授權。

`windows` 返回进程 ID、完整窗口标题、隐藏/最小化状态、AX 读取状态（失败时含 `ax_error`）、屏幕合成器可见窗口列表（`visible_windows`）、Studio 版本和会话状态。后续目标必须来自这次实际返回，不能照抄示例数字。

```bash
# 只觀察指定窗口
./Harness/bin/printlab studio-bridge inspect --studio-pid PID --window-title '完整標題'
# 恢復並激活該窗口一次，等待窗口穩定，不點擊打印按鈕
./Harness/bin/printlab studio-bridge recover --studio-pid PID --window-title '完整標題'
```

需要打開已有的單盤 `.gcode.3mf` 時，先計算當前文件 SHA-256，再運行：

```bash
./Harness/bin/printlab studio-bridge open-file --file '/絕對路徑/文件.gcode.3mf' --sha256 '實際64位哈希'
```

该命令保留原工程，在 `Runtime/studio-previews` 生成经过逐项检查的预览副本，刀路和打印参数不变，不重新切片；另开 Studio 实例并等待“载入中...”弹窗关闭后，返回新的进程 ID 和标题。`windows`、`inspect`、`recover` 与 `open-file` 不做严格 Studio 版本锁；`open-panel` 与 X2D 自动发送仍保持 fail-closed，仅对已验证的中文 Studio 版本（`02.08.02.61`）放行，新版 Studio 通过 `open-file` 打开预览后由使用者点击一次发送准备或等待界面适配验证。打开后先 `inspect` 核对实际内容，在已验证版本上再用返回的目标打开准备页：

```bash
./Harness/bin/printlab studio-bridge open-panel --studio-pid PID --window-title '文件.gcode'
```

`opened_panel: true` 表示實際讀到了“发送打印任务”窗口，**沒有點擊最終發送**。按鈕被其他窗口或通知遮擋時會拒絕點擊；先移開遮擋、重新觀察，再決定是否重試。超時或讀回失敗時先看當前窗口，不能假定動作沒發生。

## A1 外掛與最終發送

通用窗口命令不要求 X2D、AMS 或打印機名稱，因此 A1 無 AMS 也能使用。它們不創建打印批准或發送記錄，也不代替機型、材料和清板核驗。

**A1 / Ext 的最終自動發送尚未適配和實機驗證。** 工作台現有自動發送仍限已驗證的 X2D 單料 AMS 組合，Bambuddy 隊列仍要求 `use_ams=true`。不能偽造 AMS、刪除檢查或把 A1 套進 X2D 發送流程。A1 到準備頁後核對實際 A1 / Ext 與具體文件，最終發送由使用者在當前任務獲得確認後完成；已有任務已發送或結果不明時，先對帳，不再發送。

如果用戶只需要繼續當前已成功切片的打印，可以直接在 Studio 中完成，無需為了排障升級。若希望 Codex 繼續自動操作窗口，推薦升級本版，避免要求用戶長時間 debug。

## 归属边界与最小诊断采集

- **上游归属**：`Computer Use server error -10005: noWindowsAvailable` 与 `-10005: timeoutReached` 来自 Codex 的 `mcp__cua_repl.js` / `Codex Computer Use.app`（`SkyComputerUseService`），不属于 PrintLab 代码或发送助手的报错，PrintLab 只能提供独立的 `studio-bridge` 替代通道，无法修补上游 CUA 引擎。
- **最小脱敏诊断采集**：如需向 Codex Computer Use 上游或 PrintLab 补充排障证据，请在故障发生后立即运行一条只读命令（不操作打印机、不点击界面）：

```bash
./Harness/bin/printlab studio-bridge windows
```

仅保留脱敏后的 JSON 输出（重点为 `studio_version`、`session_on_console`、`screen_locked`、`accessibility`、`screen_capture` 以及实例的 `active`、`hidden`、`ax_ok`、`ax_error`、`windows` 和 `visible_windows`），连同报错时刻的单步工具调用与 Studio/macOS/Codex 版本一起反馈即可；不要上传凭据、`Runtime/` 整目录或私人模型文件。

## 报错与验证范围

錯誤包含 `code`、`stage` 和具體原因，區分權限、鎖屏、窗口缺失、激活失敗、窗口變化、遮擋和動作後未讀到結果。未知回執保留在 `Runtime/studio-bridge-ipc` 的私有目錄中；核實結果之前不要清理或重試發送。診斷只分享必要的脫敏錯誤，不能上傳整個 Runtime 或項目目錄。

本机中文 Studio `02.08.02.61` 已实际验证窗口读取、指定窗口捕获、A1 测试切片的发送准备页、遮挡拒绝、独立实例打开以及 X2D 预览；本机中文 Studio `02.09.02.62` 已实际验证 CLI 离线切片、独立预览实例、`windows`/`snapshot` 与带图标前缀的 `～｜打印单盘` OCR 识别定位（未点击最终发送，未验证 `02.09.02.62` 的自动发送对话框）。A1、A1 mini、P1S、X1 Carbon、X2D 的合成模型均通过官方 CLI 切片。没有 A1 实体发送验证，也没有复现报告者完全相同的底层错误。详细范围见 [机型说明](MACHINE_SUPPORT.md)。

#7 保持開放，等待報告者用新助手做一次不發送的窗口複驗。成功只確認新路徑在其電腦可用，不能據此聲稱 Codex 的窗口引擎已修復。

## 可以直接給觀眾的 Codex

```text
请将我的 PrintLab 按官方 docs/UPGRADING.md 升级到最新版本，保留工程、配置、设备、材料和任务记录，不重发旧任务。
按 docs/STUDIO_COMPUTER_USE.md 构建 PrintLab发送助手，读取 windows；只在缺权限时引导我完成一次系统授权。
我的配置是 A1、0.4 mm、PLA、无 AMS、Ext。保留实际配置，不套用 X2D/AMS。
复用已有正确切片，计算 SHA-256，通过 studio-bridge open-file 打开独立预览，inspect 核对后（如 Studio 版本在已验证范围内再用 open-panel）打开发送准备页。不要最终发送，不要反复调用失败的 Computer Use。
报告成功到哪一步；失败只给我 code、stage、脱敏原因和一个最少操作。超时先读回，不重放动作。不要上传凭据或私人工程。
```
