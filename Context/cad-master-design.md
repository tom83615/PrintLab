# 主模型與同源試模

每個專案明確主設計入口、共享參數、座標基準、毫米單位、受保護介面和各部件派生關係，記錄在 `Review/cad-master-design.md`。

- 主腳本生成整件與測試件，關鍵介面共用函數和參數。
- 儲存原生腳本、參數、依賴版本、原件及匯出 hash。
- STL、STEP、GLB 和 3MF 都關聯本輪輸入。CAD 使用毫米，GLB/Blender 的米制轉換單獨核對。
- build123d 候選可經 STEP 交給現有 CadQuery 匯出鏈。凍結 STEP 與輸入參數，並核對轉換前後尺寸和體積。
- 檢查最小壁厚、封閉性、連通體、重疊、裝入/拆出路徑及所需間隙。接觸距離為零時繼續檢查穿透體積。
- 當前腳本支援 cadquery/blender build。Text-to-CAD 的原生查看與匯出由獨立外掛程式提供。

正式版本由當前專案負責人合入。候選使用獨立路徑，保留上一版和使用者選擇，版本變化使舊檢查結果過期。

## Test-piece scope and frozen dependencies

A test piece may omit unrelated geometry or add a clearly identified carrier, but must preserve the interface, insertion path and conditions it is meant to test. Record what was omitted and whether its shorter span, stiffness, material or orientation limits the result. Apply the same validated geometry back to the same master source; do not redraw an approximate replacement from remembered dimensions. Recheck the full assembly after reintegration.

Freeze the local scripts, parameters, inputs and conversion settings used by a released version. A cached CAD document ID or matching bounding box is not a reproducible source record. When shared inputs change, identify affected exports, previews, checks and slices and regenerate them in a new revision. Keep historical checks attached to their original revision and leave approved/issued packages immutable.

These provenance and scope judgments remain agent-reviewed evidence; they are not a claim that every geometric dependency is automatically tracked. Preview availability does not replace matching the displayed geometry to its frozen source.
