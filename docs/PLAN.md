# 技術分析與開發規劃（PLAN）

本文件整理自對 `reference/advanced-daisenryaku` 原始碼與文件（`DEVELOPMENT.md`、`docs/notes/text.md`、`docs/notes/translation-rom.md`、`docs/notes/hd-graphics.md`、`docs/notes/windows.md`）的實測分析，並規劃繁體中文版的分階段實作策略。

---

## 一、上游架構關鍵發現

1. **翻譯不是外掛字幕，而是「原版 ROM → 擴充 3 MiB 多語系 ROM + 4× HD Pack」**
   - `tools/translate_rom.py` 讀取 1 MiB 日文 Rev A 原版 ROM，擴充為 3 MiB 的 `ad-tr.md`。
   - 透過 68000 補丁在 `$210000–$2FFFFF` 掛載最多 **65,536 個 16×16 擴充字模**（以 `FF F0 <u16>` 編碼），並以 `ad_lang.c` 支援多語系即時切換。
   - `tools/hdpack.py` 同步產出 4× 解析度的 `pack.bin`，讓遊戲在 VDP 渲染層直接以銳利高清字型替換 1× 文字圖塊（按 `F10` 可即時切換 HD／原版像素）。

2. **操作體驗已完全符合純手把／鍵盤訴求**
   - 不含滑鼠魔改介面，維持原版 MD 十字鍵＋A/B/C/Start 邏輯。
   - 支援 `settings.ini` 自訂鍵盤與手把按鍵配置，並內建右扳機無段快轉、敵方回合自動快轉、16:9 廣角地圖（`F9`）。

---

## 二、Windows 繁體中文化必須解決的 3 個核心課題

### 課題 1：Windows 原生字型光柵化（取代 macOS CoreText）
- **現況**：上游 `tools/hd/typeface.py` 透過 `swift tools/hd/glyphs.swift`（macOS CoreText）將 TTF 字型光柵化成 1× 與 4× 點陣，因此在 Windows 上無法直接執行 `translate_rom.py` 和 `hdpack.py`。
- **規劃解法**：在 `tools/hd/` 實作跨平台 Python 字型光柵化模組（使用 `Pillow` / `freetype-py`），維持與 `typeface.py` 完全相同的回傳格式 `(w, h, grey_bytes, left, top, advance)`，讓整條繁體中文建置管線在 **Windows 上 100% 獨立運作**。

### 課題 2：8×8 固定 8 字元名稱表（地形、劇本、軍團、兵器、武裝）的中文化
- **現況**：遊戲內有兩套文字系統：
  - **16×16 文字**（選單、對話、錯誤訊息、開頭歷史事件、戰役簡報與戰果）：已由上游完全重導向並支援 65,536 擴充字模，**直接套用繁體中文最順利**。
  - **8×8 固定長度名稱表**（`names-terrain`、`names-scenarios`、`names-armies`、`names-units`、`names-weapons`，每筆最多 8 byte）：原版為 1 byte 單字元編碼，且 1× 8×8 像素空間無法容納複雜繁體漢字。
- **規劃解法（待實測驗證二選一）**：
  - **方案 A（推薦，兼顧原味與清晰度）**：檢查 8×8 繪字常式並為繁體中文擴充字元映射表，搭配 4× HD Pack（每格實際解析度達 **32×32 px**）清晰渲染繁體中文兵器／地名／軍團名；或將 8×8 兩格（16×8 / 16×16）組合顯示 4 個清晰中文字（如「四號戰車」「梅塞施密」「莫斯科」）。
  - **方案 B（過渡版／極簡優先）**：第一階段先完整中文化所有 16×16 介面、選單、戰役簡報與對話；兵器與地名表保留經典日文漢字＋英文代號或優先轉換為已存在字模，再於第二階段專攻 8×8 擴充。

### 課題 3：繁體中文字型挑選與視覺一致性
- 避免系統預設粗劣黑體／新細明體，優先在 `assets/fonts/` 測試以下開源可自由散佈字型（SIL OFL）：
  - **16×16 / 簡報／選單**：*Fusion Pixel（縫合像素 12px）*、*俐方體（Cubic 11）*、或 *思源黑體 / Noto Sans TC*（評估 4× HD 渲染銳利度與像素風格融合度）。
  - 需實測 1× 模式下（關閉 HD）與 4× HD 模式下的字距、行高與邊框留白。

---

## 三、分階段實作路線圖

### Phase 0：環境就緒與基準驗證
- [ ] 準備日版 Rev A 原版 ROM 放入 `roms/` 並驗證 CRC32 (`E0D5E18A`)。
- [ ] Clone `mstan/segagenesisrecomp` 至 `third_party/segagenesisrecomp` 並對齊 `reference/advanced-daisenryaku/recomp/RECOMPILER_COMMIT`。
- [ ] 確認本機 Windows 編譯環境（Visual Studio 2022 Build Tools / MSVC x64、CMake、Ninja、Python 3.11+、Git Bash）。
- [ ] 確認原版（`jp`）在 Windows 上可成功編譯並以手把／鍵盤正常啟動遊玩。

### Phase 1：打通 Windows 中文建置管線（最小可玩 POC）
- [ ] 實作 Windows Python 字型光柵化器（取代 `glyphs.swift`）。
- [ ] 在語系區塊加入 `zh`（繁體中文）語系代碼並測試系統選單切換與自動偵測。
- [ ] 放入試用繁體中文字型，先翻譯主選單與少數介面字串，驗證 16×16 渲染與 4× HD 效果。

### Phase 2：核心介面與術語統一翻譯
- [ ] 完善 `translation/glossary-zhtw.md`（二戰德軍／盟軍兵器、職稱、地形、指令譯名）。
- [ ] 翻譯 `translation/zh-tw/text.toml`（所有選單、錯誤訊息、指令、介面提示、開頭年表）。
- [ ] 調整鍵盤預設按鍵映射（確保無手把時用鍵盤玩也直覺順手）。

### Phase 3：8×8 名稱表與戰役文本完整中文化
- [ ] 實作並驗證 8×8 名稱表（地形、劇本、軍團、單位、武器）的繁體中文顯示方案。
- [ ] 翻譯戰役簡報與結果（`brief-missions.toml`、`brief-results-1~3.toml`）。
- [ ] 視需求重繪開頭副標圖塊（「德意志電擊作戰」等）放於 `assets/graphics/`。

### Phase 4：測試、校對與 Windows 封裝發布
- [ ] 實際遊玩測試（標準模式、戰役模式、存檔讀檔、F9 廣角地圖、F10 HD 切換、快轉）。
- [ ] 檢查是否有文字溢位、切字、漏翻或錯別字。
- [ ] 打包乾淨的 Windows 發布資料夾至 `dist/`（含啟動器、`translation.bps`、`pack.bin`、中文說明）。
