# 一格一針 · Pixel to Pattern

把圖片轉成鉤針織圖，先用手邊的線色試配，再依試織密度估算成品尺寸。每一格代表一針。介面使用繁體中文，影像處理在自己的電腦上執行。

A local web app that turns an image into a crochet chart. Limit the palette to yarn you own, preview the finished proportions and export a symbol for every stitch. The interface is in Traditional Chinese.

[安裝與試用](#quick-start) · [English guide](#english) · [四色符號織圖 PNG](examples/fox-chart.png) · [逐針資料 CSV](examples/fox-chart.csv)

| 原圖 · Source | 四色 · 4 colors | 六色 · 6 colors |
|:---:|:---:|:---:|
| ![用程式繪製的狐狸和樹葉](examples/fox.png) | ![四色織圖，狐狸和葉子共用米色背景](examples/fox-4.png) | ![六色織圖，增加了背景和尾巴的明暗層次](examples/fox-6.png) |
| 720 × 720 px | 167 次列內換色 | 242 次列內換色 |

兩張織圖都是 **40 × 40，共 1,600 針**。這隻狐狸用四色就能保留眼睛與耳尖，六色則保留更多背景層次，全圖合計多換色 75 次。程式逐列計算相鄰針目的顏色變化，沒有計入換排或藏線。實際工時還會受到鉤織方式影響。

## Quick start

在專案根目錄以 Python 3.13 建立虛擬環境。以下適用 macOS 或 Linux。Windows 可在啟用虛擬環境時改用 `.venv\Scripts\Activate.ps1`。

Run these commands from the project root with Python 3.13. On Windows, use `.venv\Scripts\Activate.ps1` for the activation step.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

開啟 [http://127.0.0.1:8765](http://127.0.0.1:8765)，啟動後會自動載入狐狸範例。按 Ctrl+C 關閉。若連接埠已被占用，可執行 `python app.py --port 8766`，並改用對應網址。

Open [the local app](http://127.0.0.1:8765) to try the built-in fox. Stop it with Ctrl+C. If the port is in use, add `--port 8766` and open the matching address.

## 試做一張圖

1. 保持預設 40 × 40，選「色塊簡化」及「比較 2／3／4／6 色」，觀察狐狸臉部、背景與列內換色次數。
2. 在「我的線色」新增常用線材，勾選至少兩種不同的顏色，再開啟「只用我有的線色」。如需保留圖案邊界，可只替換其中一個色號。
3. 啟用「實際針目比例」。假設試織 20 針寬 10 公分，20 排高 12 公分，則 40 × 40 的成品預估為 20 × 24 公分。留意方格預覽與成品比例的差異。
4. 下載附符號及圖例的 PNG 或 SVG，或匯出 CSV、JSON。織圖從**左上角**起算，逐列向下。來回鉤織時，請依實際起針方向決定每排的讀取順序。

支援 PNG、JPEG 和 WebP，圖片上限 15 MiB、2,000 萬像素。寬高各 4–200 針，最多 24 個色號。線色清單儲存在本機瀏覽器，圖片由本機 Flask 程式處理。去背結果會暫存在程序記憶體。這是單機工具，請保持預設的本機連線設定。

## 設計與實作

| 問題 | 做法 | 相關程式 |
| --- | --- | --- |
| 試織的針目不一定是正方形 | 先用實測寬高比決定裁切或留白，再分配顏色。輸出成品預覽時，每針至少保留一個像素。 | [engine.py](crochet/engine.py) · [export.py](crochet/export.py) |
| 縮圖後的細節容易變成孤立色點 | 依色數簡化紋理，在 CIELAB 空間選色，統計四連通、最多兩針的小色塊。 | [colors.py](crochet/colors.py) · [統計方式](crochet/engine.py#L369-L385) |
| 手邊只有有限的線色 | 從勾選的線色中逐一選取能降低整體色差的顏色，再嘗試逐色替換。 | [yarn.py](crochet/yarn.py) |
| 輪廓和紋理難以區分 | 可比較四種方法，檢查低對比輪廓和細線是否被濾除。 | [輪廓說明](docs/outline-methods.md) · [outlines.py](crochet/outlines.py) |
| 快速拖曳滑桿可能讓舊結果覆蓋新圖 | 合併連續輸入、取消過期請求，只有目前版本可以更新畫面。 | [app.js](static/app.js) |

## English

1. Start with the fox and use **比較 2／3／4／6 色** to compare palettes at a fixed stitch count. Both examples above use 1,600 stitches. Four colors give 167 within-row changes and six give 242. These counts exclude transitions between rows and are a guide to complexity.
2. Add at least two distinct yarn colors and enable **只用我有的線色** to restrict the palette. Color selection uses a weighted search in CIELAB followed by single-color swaps.
3. Enable **實際針目比例** and enter a swatch measurement. If 20 stitches measure 10 cm across and 20 rows measure 12 cm high, a 40 × 40 chart is about 20 × 24 cm.
4. Export a labeled PNG or SVG, a proportion-corrected preview, CSV or JSON. Row one starts at the top left. Choose the reading direction for each row according to your crochet technique.

The app accepts PNG, JPEG and WebP images up to 15 MiB and 20 megapixels. Charts support 4–200 stitches per axis and up to 24 colors. Yarn preferences stay in browser storage. The local Flask process handles images and caches recent background masks in memory. Keep the server bound to the loopback address.

## Tests and examples

在啟用的虛擬環境中執行。Node.js 僅用於測試瀏覽器端模組，無需安裝 npm 套件。最後一行會以程式繪製狐狸，重新產生本頁的圖片、逐針 CSV 與換色統計。

Run in the activated environment. Node.js is used only for the JavaScript tests, which have no npm dependencies. The last command rebuilds all five sample files using [the procedural illustration](crochet/demo.py), then prints the stitch and color-change counts.

```sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
node --test tests/test_network.mjs tests/test_yarns.mjs
python -m examples.make_demo
```

[Regression tests](tests/test_app.py) check that even a 4 × 200 chart at a stitch width-to-height ratio of 0.1 preserves all four columns in the exported preview. The example metrics above were generated with Python 3.13, NumPy 2.5.4, OpenCV 4.14.0 and Pillow 12.3.0. Different library versions may shift color boundaries slightly.
