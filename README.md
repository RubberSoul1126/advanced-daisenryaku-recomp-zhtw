# Advanced Daisenryaku —《大戰略：德意志電擊作戰》繁體中文重編譯版

以 1991 年 Mega Drive 日文版《大戰略：德意志電擊作戰》為基礎的非官方繁體中文化專案。透過靜態重編譯方式在 Windows 上原生執行，提供完整的繁體中文翻譯，並改善畫面、操作與快轉體驗。macOS 與 Linux 版列入後續規劃。

## 現有版本特色

現有 Windows 版沿用原版 4:3 介面。開發中的 v2.0 將以 16:9 重新設計戰術地圖與操作介面。

- 繁體中文介面、單位與武器名稱；43 關任務簡報與 93 篇戰果及歷史報告皆已全部翻譯為繁體中文。
- 採用高解析度繁體中文字型與 xBR 4× 畫面柔化。
- 可使用原版標準戰術畫面，也可切換至原本四倍範圍的全景戰術畫面進行遊戲。
- 預設敵軍思考加速，並支援戰鬥畫面倍速自由調整，解決在模擬器中快轉錯過戰鬥畫面的問題。
- 解決原版遊戲在模擬器中方向鍵過於敏感、按一格跳兩格的問題。
- 支援手把及鍵盤操作。

## 遊戲畫面

![遊戲截圖 1](docs/screenshots/PIC-1.png)
*原版的遊戲戰術畫面，採用清晰易讀的繁體中文黑體字，配上 xBR 4× 優化的畫面。*

![遊戲截圖 2](docs/screenshots/PIC-2.png)
*切換至全景戰術畫面，依舊可以移動部隊發動攻擊，戰場形勢一目了然。*

![遊戲截圖 3](docs/screenshots/PIC-3.png)
*部隊列表畫面，全部繁體中文化。*

![遊戲截圖 4](docs/screenshots/PIC-4.png)
*原汁原味的戰鬥單位詳細畫面，掛載武器中文化，不會再看不懂了！*

## 安裝方式

### Windows 可攜版

1. 從 GitHub 的 **Releases** 下載 **Windows 可攜版** ZIP，完整解壓縮到你有寫入權限的資料夾。
2. 執行 `AdvancedDaisenryaku.exe`。首次啟動時，依畫面提示選取符合下表規格的 **Mega Drive 日文原版 ROM**。

**存檔位置**：存檔在遊戲資料夾內的 `data/`。重新下載或換電腦時，可以把原本的 `data/` 複製到新的遊戲資料夾，接續遊玩。

**移除遊戲**：關閉遊戲後，刪除解壓縮出來的遊戲資料夾即可。想保留進度的話，請先把 `data/` 複製到其他位置。

| 原版 ROM  | 規格                                                                 |
| ------- | ------------------------------------------------------------------ |
| 版本      | `Advanced Daisenryaku - Deutsch Dengeki Sakusen (Japan) (Rev A)`   |
| 格式與大小   | 未壓縮的 `.md` 或 `.bin`，1,048,576 bytes（1 MiB）                         |
| CRC32   | `E0D5E18A`                                                         |
| SHA-256 | `47360b90ee077c2df7bb8f8bb6f46bbea25d7e5b1fd975cdf507c1048d80b062` |

## 預設操作

| 操作 | 鍵盤 | Xbox 配置手把 |
| --- | --- | --- |
| 移動游標、選擇項目 | 方向鍵 | 十字鍵 |
| 確認、選取單位 | `Z` | `A` |
| 取消、返回 | `X` | `B` |
| 地圖選單、資訊 | `C` | `X` |
| Start | `Enter` | 選單鍵（Menu） |
| 切換近景／拉遠視角 | `F9` | `Y` |

全螢幕時按 `Esc` 可回到視窗。原版的三個正式存檔位置可從遊戲內的記錄選單使用。

## 專案資料

- [繁體中文翻譯](translation/zh-tw/) 與[術語表](translation/glossary-zhtw.md)
- [重編譯程式](src/recomp/)與[框架補丁](src/patches/)
- [繁中 ROM 與字庫建置腳本](tools/hd/build_zhtw.py)

回報問題時，請附上遊戲版本、劇本名稱、重現步驟和截圖。若與操作有關，也請註明使用鍵盤或手把。


## 原版 ROM、授權與致謝

本專案為非官方繁體中文衍生改版，遵循上游專案之 **PolyForm Noncommercial 1.0.0** 授權條款（禁止商業用途），詳見 `LICENSE` 與 `NOTICE.md`。原作名稱、ROM 和遊戲素材的相關權利歸各權利人所有；本專案與原作權利人及上游作者無關。

發行包提供補丁，由玩家在本機對自備的日文原版 ROM 套用，未附原版 ROM 或套用補丁後的 ROM。

- 上游靜態重編譯專案：[hexporter/advanced-daisenryaku](https://github.com/hexporter/advanced-daisenryaku)
- 靜態重編譯框架：[mstan/segagenesisrecomp](https://github.com/mstan/segagenesisrecomp)
- 畫面縮放：xBR 4× 移植自 Josep del Rio 的 xBRjs（MIT），演算法原作者為 Hyllian（授權原文見 `LICENSE-xBR.txt`）。
- 高解析度繁體中文字型：採用 Google 思源黑體／思源宋體（Noto Sans / Serif CJK TC），依 SIL Open Font License (OFL) 1.1 授權使用。
