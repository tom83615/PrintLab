# 從想法到實物

## 接手與需求

先讀本機偏好、設備卡和目標專案交接。執行 `printlab context`，讀取當前材料。每件作品使用穩定專案 ID。將用途、實測尺寸、已有配件、受保護的介面、外觀要求和驗收條件寫入 `brief.md`，選擇與變更寫入 `decisions.md`。

使用者決定製作後，用 `printlab shop confirm / sync` 把非列印配件匯入共享購物清單。核對規格、數量、庫存和作者說明。實際購買由使用者決定。

## Choose a track

Select the simplest track that meets the requirements; record it in the project's brief or decisions. The tracks share the same project, revision, review and printing records.

| Track | Use when | Preparation |
| --- | --- | --- |
| A — Functional CAD | Dimensions, mating interfaces or structural function determine the part | Confirm measurements, model the functional geometry, then show actual views and critical dimensions. AI concepts and four concept-view sets are unnecessary. |
| B — Appearance and remix | The user is choosing a new shape or changing an existing model's appearance | Follow `image-to-print.md`: choose a shape and a spatial interpretation, or explicitly choose its function-first alternative. Protect required interfaces independently. |
| C — Existing model | An external model will be used without geometry changes | Archive the original with its hash, source, author and known license; register the project and a controlled revision, then inspect it using the actual device/material configuration. No new concept selection is needed. |

Continue a project's confirmed choices. A small dimensional or color adjustment does not automatically require another complete concept round; reassess the geometry, appearance and checks it actually affects. Source models, reference photos and generated concepts have different roles and should be labeled accordingly.

## Shape and spatial interpretation

For track B's standard route, generate comparable single-image concepts. The user selects one; then provide four sets of front, right and top views of that same design and let the user select a complete set. Save images, hashes, prompts, choices and key features. Resolve inconsistent views before proceeding. A low-detail spatial draft can clarify occlusion when needed. The optional function-first route validates interfaces before applying a confirmed style card; its explicit concept-view waiver never waives actual-model review. See `image-to-print.md`.

## 實際建模

每輪建模都先確認方法，包含空間草稿、新件和既有件改版。先說明本輪哪個特徵最影響選擇，再問「這次用參數化 CAD，還是 Blender 表面建模？」等使用者選定後，把版本、方法和適用部件記入專案 `decisions.md`。使用者在本輪要求中已指定方法時，直接記錄即可。

- **參數化 CAD** 適合孔距、卡扣、滑槽等尺寸主導的結構。既有 CadQuery 源可接續編輯。使用 Text-to-CAD/build123d 時保留 Python 源碼，草稿確認後可經 STEP 交由 SolidCraft 精修。精修後另存原生設計與 STEP，標記正式版本。大幅改形可回草稿重建再交接。[SolidCraft 操作](../docs/SOLIDCRAFT_MCP.md)
- **Blender 表面建模** 適合握把、角色或流線外殼等由輪廓和曲率主導的作品。保留控制網格與修改器，從同版幾何匯出預覽和列印網格。[Blender 建模筆記](../Library/References/Blender/surface-modeling.md)

兩條路線都要用實際模型匯出三視圖並對照選定外形。未知尺寸註明假設，關鍵配合先核對。

保留主腳本、參數、輸入、來源、毫米單位和匯出記錄。試模與成品呼叫相同介面幾何。變更共享參數後重建受影響文件。詳見 `cad-master-design.md`。

## Existing originals and display assets

Archive downloaded models by content hash, verify the copy and preserve the original download. Keep multi-file bundles intact. Record the archived path, SHA-256, source URL, author, version and known license under the project's `Sources/`; unknown provenance remains unknown. Use `printlab archive-models --source DIRECTORY` and its current `--help`, rather than assuming a fixed downloads or workspace path.

`printlab ingest-model --help` imports STEP/STL/3MF geometry into a new revision and creates mesh checks, a GLB and real-model previews. **This is a geometry import:** it combines imported meshes and creates a geometry-only 3MF. It does not preserve an author's editable object/color assignments, material profiles, modifiers, plate layout or sliced G-code. Preserve the full original separately and use the controlled editable-project route when those features must be retained. STEP/STL dimensions must be checked; import success is not proof of the intended units or fit.

Before final slicing or prepared registration, ensure `Exports/vNNN/model.glb` and `Preview/vNNN/cover.png` are present and usable for the current version. Missing display assets may be derived from that version's frozen geometry; do not replace existing model or slice bytes. Verify the displayed geometry and orientation. File existence/nonzero size alone does not prove that a preview matches the source or that an external dashboard loaded it.

## 配色與最終製作

規劃材料前，先執行 `printlab colors get PROJECT_ID`。依[設計配色流程](../docs/DESIGN_COLORS.md)使用工作區的 `colors_*` MCP 工具或 CLI 定義分件、依庫存提出配色，再讀回使用者已確認的設計。保留具名網格節點，幾何變更後重新檢查。確認配色只會儲存設計。

讀當前耗材和實際裝槽狀態，結合使用者選擇安排配色、分件和表面質感。評估擺放、支撐接觸層、換色與總耗時。對有希望的方案實際切片比較，再選擇。詳見 `x2d-final-review.md`。

讀取 Spoolman 匯入的線材透光值（`transmission_distance` / TD）。多色疊層、薄壁件、淺色高 TD 線材（如白／黃半透 PETG）包覆深色結構，或導光／透光浮雕在設計與切片前，須依實測 TD 評估外殼遮蓋厚度（`wall_loops`、`top/bottom_shell_layers`）、嵌色與內縮深度，以及是否應關閉 `flush_into_infill` 以防透底色或透出填充紋路；TD 缺值時維持待核實，不自行推估。

輸出可編輯源、幾何 3MF、正式 Bambu 工程、切片包及來源記錄，準確標註每份文件用途。Bambu 設定從使用者本機安裝的官方 Studio 讀取，按當前機型、噴嘴、列印板、材料和 AMS 對應檢查。

H2C 已安裝 FTS 時，使用者偏好以左噴嘴的較大列印空間規劃設計與切片。

## 切片交付與等待回饋

切片完成後，提供切片檔、版本、分盤、預估時間和用量，將下一步記為等待使用者回饋。此階段省略建立回執、加入待列印列表和送印。收到回饋後，依內容調整設計、切片或記錄實物結果。收到明確的列印要求後才進入送印流程。

切片交付前清理一次性切片報告。PrintLab 會在切片作業結束時清掉暫存目錄內的 `result.json` 等報告。列印任務收尾時若發現工作區根目錄仍有舊版切片留下的同類報告，確認來源後移到資源回收筒。保留正式切片包、`job.json` 和 `slicing.log`。

## 依使用者要求準備列印

暫時不列印的任務可以加入待列印列表，記錄使用的版本、材料、配件、預計時間和用量。使用者主動啟動具體任務；不要求逐任務記錄材料/設備就緒/清板/列印授權確認。批准綁定文件 SHA 和印表機身份；檔案或身份改變時重新核對。實際設備離線、忙碌、故障或明確等待清板仍會阻擋設備發送。

官方 Studio 使用同一個 PrintLab 任務記錄。先用 `studio-bridge diagnose` 檢查發送助手相容性。Windows 無 Bambuddy 時依官方 Studio 手動送印流程，由使用者直接按送出。助手只在支援的機型與介面範圍內執行，發送結果不明先對賬。每盤結束後完成實體取件與清板，再處理下一盤。詳見 `official-studio-dispatch.md` 與 `docs/PRINTING.md`。

## 實物回饋與接續

有實物回饋時，將結果關聯具體版本和材料。依使用者提供的資訊記錄尺寸、裝配、手感、強度、支撐拆除及成形缺陷，保留失敗原因與不確定性。經 PrintLab 送印的任務依實際觀察記錄發送和設備狀態。

耗材餘量使用設備報告、庫存估算或實稱資料，並註明來源。軟體報告 100% 不代表實際滿卷。每次會話寫交接，後續繼續同一專案。
