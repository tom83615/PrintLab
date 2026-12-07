# Portable fabrication lessons

These practices can inform work on different printers. They are checks to apply to the actual geometry, material and machine, not universal print settings or proof of compatibility. Keep the originating measurements, images and private project records local. A single successful trial supports only its tested conditions; proposed changes remain candidates until checked.

## Geometry and assembly

- Compare concepts with views rendered from the actual model. Keep appearance targets, measured interfaces and inferred geometry distinct; a generated image is not an engineering drawing.
- Measure connector shells, rigid strain reliefs, flexible-cable bend space and insertion/removal paths separately. A slot sized only for the cable diameter may still prevent connection or removal. Use the actual cable assembly instead of a universal clearance value.
- Derive fit samples and the finished part from the same interface geometry. Record modeled clearance separately from print error. A short or stiff test carrier does not establish the full part's flexibility, retention or load capacity.
- After scaling, mirroring or conversion, verify units, axes, hole directions and protected interfaces. CAD millimeters and GLB meters require explicit scale handling; CAD/renderer up-axis conventions may also differ.
- Inspect actual overlap as well as contact distance. Matching bounding boxes or a zero minimum distance does not establish identical interfaces or absence of interference.

## Supports, bridges and surface quality

- Plan how supports will be removed before slicing enclosed slots, narrow cavities or hollow handles. Check tool access and removal paths; consider orientation, selective supports, part splitting or self-supporting geometry while preserving required interfaces.
- Inspect the layer toolpath before removing support beneath recessed holes or overhanging cavity roofs. Verify that bridges have supported endpoints and manageable spans. Orientation changes, supported roofs or deliberately removable sacrificial geometry are options to test, not automatic fixes.
- Where a slicer uses a purge/prime tower, inspect its footprint, height, bed adhesion, motion clearance and behavior with the actual materials. A tall or narrow tower may need a different layout or stabilization; dimensions and speeds must be established for the machine and job.
- Layer height, line width, nozzle, material, cooling and speed interact. Evaluate exposed curves and overhangs with the current manufacturer's profiles and a suitable sample. Do not transplant one part's numerical recipe or attribute a defect to one variable without evidence.
- Separate as-printed defects from damage introduced while removing support. Photographs and process comparisons may narrow hypotheses, but they do not automatically establish moisture, temperature or support removal as the cause.

## Materials and manufacturing decisions

- Identify whether remaining material comes from device telemetry, an inventory estimate or weighing. A reported 100% is not proof of a full spool; impossible upward jumps or conflicting consumption records require verification. Compare realistic usable supply with the whole job and a justified reserve before committing its color/material plan.
- Match the exact material/profile identity, not just a broad family label, especially for specialized support. Verify compatibility and the real feed path; no particular support product or nozzle assignment is a universal default.
- Compare orientation, part/plate splits, support, color changes and post-processing when optimizing total time. Include every plate, startup and purge cost; unknown human changeover time is not zero. Do not weaken agreed interfaces or quality simply to reduce the estimate.

## Execution and evidence

- Inspect the actual sliced startup, loading and heating sequence for the supported machine. Configuration labels, comments, progress counters and an acknowledgement do not prove extrusion. Check the real first layer separately.
- Preserve receipts for failed, cancelled or uncertain sends and reconcile the original task before retrying or changing routes. File creation, upload, device acceptance, extrusion, machine completion and physical acceptance are different results.
- A failed transport does not prove that every available transport or storage route is unsupported. Keep software capability, installation, live readiness and hardware validation separate.
- Read current shared context at each handoff and state what was actually checked. Retain the same project ID and freeze approved/issued packages; new source changes belong to a new revision.

## Adding a lesson

Record the conclusion, applicable geometry/material/nozzle/orientation, evidence type, uncertainty, counterexamples and validation still needed. Generalize the mechanism without publishing personal preferences, exact job histories or credentials. A lesson that depends on one printer or one numerical recipe stays a scoped local note until there is evidence for a broader claim.

# 可複用的造物經驗

- 好看的概念圖需要實際模型對照。選定一套三視圖後從同源模型渲染檢查。
- USB 插頭的硬殼、硬尾和轉彎空間分別測量，線槽要驗證完整裝入路徑。
- 卡扣鬆緊通過同源小樣驗證，列印誤差和建模間隙分開記錄。
- 模型放大或鏡像後核對介面方向、孔軸、單位和保護區。
- 切片要檢查實際啟動載料和溫度順序，介面進度與設備 ACK 需要實際出料驗證。
- 支撐、材料、冷卻與擺放可能共同影響缺陷。照片和工藝對照不足時保留待驗證原因。
- 材料餘量標明設備報告、賬面估算或實稱來源。
- 失敗、取消或結果不明的發送保留原始回執，處理前先對賬。

<!-- printlab-update:p001-gyroid-3mf-diff-20261122 -->
<!-- content-sha256:90437a4b181aad825d538c7f3b5901e713fe2d31e28c69e2a7b3c266ca0a6268 -->
## 2026-11-21T16:39:16.346776+00:00

P001 reprint finding: a sliced job.gcode.3mf may store sparse_infill_pattern=gyroid in Metadata/project_settings.config but still have different_settings_to_system empty. When the selected print_settings_id names a system preset that defaults to grid, Bambu Studio can reload the project as Grid. Any process override must also list changed process keys in the process entry of different_settings_to_system (for this single-filament H2C package: [sparse_infill_pattern, ", "]). Verify the final 3MF by round-tripping it through the installed Bambu Studio CLI and checking both Metadata/project_settings.config and Metadata/plate_1.gcode; both must retain gyroid before the task is offered for Studio handoff. Confirmed on P001 job J20261122-003428-08d42e.

來源記錄

P001 reprint, 2026-11-22, job J20261122-003428-08d42e

<!-- printlab-update:p001-gyroid-diff-array-clarify-20261122 -->
<!-- content-sha256:1be68159ebeb01df1e6eeaeeaea0c2cd53859a2ec851cae6f8999d514cb2cd07 -->
## 2026-11-21T16:39:48.806242+00:00

補充精確欄位位置：different_settings_to_system 的陣列第一項是工藝差異清單；單材料任務其餘兩項留空。Gyroid 的合法記法為三項陣列，第一項包含 sparse_infill_pattern，第二與第三項為空字串。

來源記錄

P001 corrected 3MF metadata check, 2026-11-22

<!-- printlab-update:cad-draft-then-solidcraft-20261122 -->
<!-- content-sha256:6f56787956503cd80de73d038d2d49dc06280dd2b04d895cf6af92cf59232120 -->
## 2026-11-22T14:06:36.993555+00:00

CAD 交接採草稿後精修：先用 Text-to-CAD 建立草稿並保留 Python 源碼，再匯出 STEP 到 SolidCraft 由 AI 與使用者共同修正。重大改變才回 Text-to-CAD 重建草稿；SolidCraft 的修改另存原生設計與 STEP，並明確標記目前正式版本，因兩邊不會自動同步。

來源記錄

使用者 2026-11-22 訊息：「Text-to-CAD 先做草稿，之後輸出 .STEP 讓 AI、我人類用 SolidCraft 修正，除非變化太大才重新建成草稿。」
