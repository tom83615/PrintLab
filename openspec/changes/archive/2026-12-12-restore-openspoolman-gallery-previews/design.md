## Context

來源將列印圖片放在各筆編號卡片內，圖片檔名和紀錄時間可能不同。

## Goals / Non-Goals

依包含圖片的卡片配對紀錄，沿用既有歷史流程。

## Decisions

接受 OpenSpoolMan 列印圖片目錄下的站內圖片路徑，並用設定的服務網址組成完整連結。瀏覽器透過既有預覽欄位直接載入圖片。

## Risks / Trade-offs

瀏覽器需要能存取設定的 OpenSpoolMan 網址。來源缺圖時顯示圖冊既有佔位提示。
