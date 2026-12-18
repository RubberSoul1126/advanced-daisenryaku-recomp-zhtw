# Advanced Daisenryaku（大戰略：德意志電擊作戰）繁體中文版

基於 Sega Mega Drive 經典版《アドバンスド大戦略 －ドイツ電撃作戦－》（1991）與開源靜態重編譯專案 `hexporter/advanced-daisenryaku` 規劃的**繁體中文原生遊玩版本**。

## 設計原則

1. **原汁原味操作**：完全採用手把或鍵盤模擬 MD 手把操作，不改寫成滑鼠驅動的魔改介面。
2. **清晰耐看的中文字型**：保留 MD 經典介面排版與 `320×224` / HD 4× 像素美感，搭配清晰易讀的繁體中文字型（點陣／黑體評估），避免生硬醜陋的系統字體。
3. **保留原生重編譯優勢**：沿用靜態重編譯的原生執行效能（敵軍回合自動快轉、16:9 廣角地圖切換、即時語系切換），無須受限於原版 MD 主機的漫長 AI 思考時間。
4. **純淨版權隔離（BYOR）**：專案不含任何原版遊戲 ROM 或受版權保護素材，執行／建置時由使用者自備日文原版 ROM。

## 必要原版 ROM 規格

| 項目 | 規格 |
|---|---|
| 遊戲版本 | `Advanced Daisenryaku - Deutsch Dengeki Sakusen (Japan) (Rev A)` |
| 檔案大小 | `1,048,576 bytes`（1 MiB，未壓縮 `.md` 或 `.bin`） |
| CRC32 | `E0D5E18A` |
| SHA-256 | `47360b90ee077c2df7bb8f8bb6f46bbea25d7e5b1fd975cdf507c1048d80b062` |

> 請勿放入網路流傳的漢化修改版 ROM，靜態重編譯與翻譯管線必須對齊上述日文 Rev A 原版位址。

## 目錄規劃

```text
advanced-daisenryaku-zhtw/
├── README.md                    # 本專案總覽與快速指南
├── config.example.env           # 本機 ROM 與工具鏈路徑設定範本
├── docs/
│   └── PLAN.md                  # 詳細技術架構分析、中文化難點與分階段實作計畫
├── reference/
│   └── advanced-daisenryaku/    # 上游 hexporter/advanced-daisenryaku 原版 clone（唯讀參考）
├── third_party/                 # 第三方工具鏈（預計放置 mstan/segagenesisrecomp）
├── roms/                        # 本機原版 ROM 放置區（已加入 .gitignore，不入版控）
├── assets/
│   ├── fonts/                   # 繁體中文字型檔（TTF/OTF 像素字型或黑體）與字型授權
│   └── graphics/                # 中文化圖片圖塊（如開頭副標「德意志電擊作戰」等）
├── translation/
│   ├── glossary-zhtw.md         # 繁體中文軍事／兵器／戰役／介面術語統一表
│   └── zh-tw/                   # 繁體中文翻譯 TOML 檔案（對應上游 translation/<code>/）
├── src/
│   ├── recomp-game/             # 遊戲層 C Hook 擴充（zh 語系切換、按鍵設定、8x8 顯示調整等）
│   └── patches/                 # 針對上游專案或 segagenesisrecomp 的補丁檔
├── tools/
│   └── hd/                      # Windows 跨平台字型光柵化與中文化建置腳本
├── build/                       # 編譯暫存與中間產物（.gitignore）
└── dist/                        # 最終 Windows 可玩發布包（.gitignore）
```

## 授權與致謝

- 參考上游：`hexporter/advanced-daisenryaku`（PolyForm Noncommercial 1.0.0）
- 靜態重編譯框架：`mstan/segagenesisrecomp`
- 本專案為非官方同人中文化與技術研究，僅供個人學習與非商業交流使用。
