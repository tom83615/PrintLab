# Tasks

## 1. OpenSpec 規格與設計確認

- [x] 1.1 建立 `add-h2c-lan-direct` change 的 `proposal.md`、`design.md` 與 `specs/`（對齊 `print-dispatch` 與 `printer-supply-snapshot`），並以 `openspec validate "add-h2c-lan-direct"` 驗證通過。

## 2. 純 Python 標準庫區網傳輸層實作

- [x] 2.1 實作 `Harness/printlab/bambu_lan_transport.py`：包含錯誤脫敏（`redact_secrets`）、MQTT 3.1.1 封包編解碼與 `merge_print_report`、`MQTTSClient`（含 `fetch_snapshot` 與 QoS 1 `publish_and_watch`）及 `ImplicitFTPSClient`（`TLSv1.2` session 複用、不可覆蓋上傳、目錄列舉），並以單元測試驗證協定邊界與 Mock 行為。

## 3. H2C 區網直連工作流與發送器

- [x] 3.1 實作 `Harness/printlab/bambu_lan.py`：包含私密憑據載入與非秘鑰 `public_binding`、H2C 雙活躍噴嘴／6 顆刀庫噴嘴／AMS 2 Pro／AMS HT（`128`）／外掛虛擬槽（`254`/`255`）遙測解析與脫敏、離線 3MF 雙重稽核（`slicer_guard` + `inspection.inspect` + MD5）、`project_file` 指令組裝、FTPS `/` 與 `/cache` 上傳、不可自動重試回執、韌體拒收識別及精確 `reconcile`，並以離線及 Mock 測試驗證。
- [x] 3.2 實作 `Harness/printlab/lan_sender.py`：提供與 `native_sender`／`queue_sender` 一致的 `capability` 與 `dispatch` 接口，並驗證於無回執預檢失敗時轉拋 `BeforeSendError`。

## 4. PrintLab 核心模組與 CLI 整合

- [x] 4.1 更新 `core.py`、`bambuddy.py`、`official.py`、`prepared.py`、`workbench.py`、`supplies.py`、`workspace.py` 與 `dispatch_plan.py`，整合 `bambu_lan` 路線且完整保留 Windows 官方 Studio 手動路線與既有 Bambuddy/X2D 路線。
- [x] 4.2 更新 `Harness/printlab/cli.py`，新增只讀子指令 `printlab lan status|probe|check` 並驗證輸出無秘鑰外洩。

## 5. 離線與 Mock 單元測試及只讀實機驗證

- [x] 5.1 建立並執行 `Harness/tests/test_bambu_lan.py` 與既有相關回歸測試套件（全離線與 Mock，零實體寫入或控制指令），確認全數通過且合成 IP / `access_code` 不會出現在任何產出。
- [x] 5.2 執行純只讀實機探測 `printlab.ps1 lan probe`，確認實機 MQTTS `8883` 與 Implicit FTPS `990` 正常讀回且輸出完全脫敏，未執行任何上傳或控制動作。

## 6. 首次實機驗收與收尾歸檔（須待使用者核對與單次批准後執行）

- [x] 6.1 向使用者核對機台端 `Developer Mode` 開啟、熱床清空、`Textured PEI Plate` 與 AMS PETG 槽位，於獲得單次明確批准後以 `3DBenchy-H2C-0.20mm-PETG-Textured-PEI.gcode.3mf` 執行首次實機直連送印與對帳驗收。
- [x] 6.2 完成實機驗收後執行 `openspec archive add-h2c-lan-direct` 並連同相關程式碼與測試單一 commit 提交至 `tom83615` 分支（不含無關未提交檔案）。
