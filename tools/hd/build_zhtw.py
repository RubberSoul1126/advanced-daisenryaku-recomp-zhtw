#!/usr/bin/env python3
"""Style-C Traditional Chinese Windows ROM & 8-bit AA HD Tile Pack builder (Rev 2).

Typography (Style C — Multi-Weight + Unified Proportional ASCII Reflow):
  - Small 8x8 HUD/Battle/Upgrade/Menu strips (32px tall) & 8x8 ASCII/digits:
      SarasaUiTC-SemiBold.ttf (Weight 600, unified cap height ~21px + VDP proportional reflow)
  - Medium 16x16 UI/Menus/Specs/Errors (64px cells):
      SarasaUiTC-Bold.ttf (Weight 700)
  - Mid-Secondary 16x16 Info & Briefing Body (82% of big, Bold 700):
      SarasaUiTC-Bold.ttf (Weight 700, clear hierarchy below Serif/Black headlines)
  - Big 16x16 Unit/Weapon/Terrain Title Strips (512x64, tight Roman numerals):
      NotoSansTC-VF.ttf (Weight 900 Black)
  - Epic Titles / Scenario & Army Headers / Briefing Headlines / Subtitle:
      SourceHanSerifTC-Heavy.otf (Weight 900 Heavy) / Bold (700)

Outputs:
  - build/rom/ad-zhtw.md      (3 MiB Traditional Chinese ROM)
  - build/hd/pack-zhtw.bin    (GHDPACK1 with kinds 0, 3, 4, 5, 6, 7 + reflow aux metadata)
"""
import argparse
import hashlib
import json
import os
import struct
import sys
import tomllib
import unicodedata
import zlib
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UP_ROOT = os.path.join(ROOT, "reference", "advanced-daisenryaku")
UP_TOOLS = os.path.join(UP_ROOT, "tools")
sys.path.insert(0, UP_TOOLS)
sys.path.insert(0, os.path.join(UP_TOOLS, "hd"))

import adtext  # noqa: E402
import nemesis  # noqa: E402
import translate_rom as tr  # noqa: E402

FONT_SARASA_SB = os.path.join(ROOT, "assets", "fonts", "SarasaUiTC-SemiBold.ttf")
FONT_SARASA_BD = os.path.join(ROOT, "assets", "fonts", "SarasaUiTC-Bold.ttf")
FONT_NOTO_VF   = r"C:\Windows\Fonts\NotoSansTC-VF.ttf"
FONT_SERIF_HVY = r"C:\Windows\Fonts\SourceHanSerifTC-Heavy.otf"
FONT_SERIF_BD  = r"C:\Windows\Fonts\SourceHanSerifTC-Bold.otf"

DEFAULT_JP_ROM   = os.path.join(ROOT, "roms", "Advanced Daisenryaku (J) [!].bin")
DEFAULT_OUT_ROM  = os.path.join(ROOT, "build", "rom", "ad-zhtw.md")
DEFAULT_OUT_PACK = os.path.join(ROOT, "build", "hd", "pack-zhtw.bin")

ZH_TEXT_TOML    = os.path.join(ROOT, "translation", "zh-tw", "text.toml")
ZH_NAMES_TOML   = os.path.join(ROOT, "translation", "zh-tw", "names.toml")
ZH_BRIEF_TOML   = os.path.join(ROOT, "translation", "zh-tw", "brief-missions.toml")
ZH_RESULTS_TOML = os.path.join(ROOT, "translation", "zh-tw", "brief-results.toml")
INITIATIVE_JSON = os.path.join(ROOT, "translation", "zh-tw", "initiative-tiles.json")

SCALE = 4
RENDER_PX = 160
FONT8_BASE = 0x03850E
FONT8_SKIP = set("―’")
SYMBOLS = set("ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ㎜㎏")
ROMAN_SET = set("ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ")
QUARTERS = ((0, 0), (8, 0), (0, 8), (8, 8))

# Token encoding using 66 unused katakana slots:
#   $49..$88 = digits 0..63
#   $9A = 4-byte long token marker [0x9A, HI, LO, CHK, SPACE...]
#   $99 = 2-byte short label marker [0x99, IDX, SPACE...] (for 2-3 char table headers)
TOK_SHORT_CODE  = 0x99
TOK_MARKER_CODE = 0x9A
TOK_DIGIT_BASE  = 0x49  # 64 codes: $49..$88

# Addresses of 16x16 strings that use SourceHanSerifTC-Heavy (Style C war headlines/epigraph/scenario label)
SERIF_STRING_ADDRS = {
    0x0EF242,  # 劇本 (Scenario card label — matches 白色方案 in Serif Heavy!)
    0x0EFB58,  # 願這場悲劇永不再重演 (Intro epigraph)
    0x0EFE49,  # 獲得大勝。
    0x0EFE56,  # 獲得勝利。
    0x0EFE63,  # 雙方平手。
    0x0EFE71,  # 你戰敗了。
}

# Addresses of 16x16 secondary metadata strings rendered in `mid` size (82% Bold 700) for clean hierarchy
# Note: $0EF43A (天候) stays BIG & centered for the System Settings menu; $010F30 (Turn/Status screen)
# is patched separately to a dedicated right-aligned mid string '天候：'!
MID_STRING_ADDRS = {
    0x0EF109, 0x0EF10C, 0x0EF10F, 0x0EF112, 0x0EF115, 0x0EF118,  # 晴朗..暴雪
    0x0EF11B, 0x0EF11F, 0x0EF123, 0x0EF127, 0x0EF12B,            # 溫帶1..亞寒帶
    0x0EF499,  # 氣候 (Scenario card)
    0x0EF5B2,  # 積水：
    0x0EF5CD,  # 通常
    0x0EF5D2,  # 雨
    0x0EF5D4,  # 雪
}

# Unit Specs vertical weapon-table header chars (對空..彈數): 33px square Bold 700, centered!
SMALL_STRING_ADDRS = {
    0x0EF32A, 0x0EF32C, 0x0EF32E, 0x0EF330, 0x0EF332, 0x0EF334, 0x0EF336, 0x0EF339,
    0x0EF33C, 0x0EF33E, 0x0EF340, 0x0EF343, 0x0EF345, 0x0EF347, 0x0EF34A, 0x0EF34C,
}

# Alignment overrides for specific 16x16 strings (note: translate_rom checks "center", American spelling!)
ALIGN_STRING_ADDRS = {
    # Scenario card left labels (all right-aligned to col 13!)
    0x0EF242: "right",   # 劇本
    0x0EF499: "right",   # 氣候
    # Map C-button main menu (3-cell, all truly centered!)
    0x0EF3C6: "center",  # 設定
    0x0EF3CB: "center",  # 全自動
    0x0EF3D1: "center",  # 全體圖
    0x0EF3D8: "center",  # 部隊表
    0x0EF3DF: "center",  # 狀況表
    0x0EF3EE: "center",  # 收入表
    0x0EF3F5: "center",  # 開發表
    # Standard-mode & System menu (4-cell, all truly centered!)
    0x0EF3E6: "center",  # 狀況表 (standard mode)
    0x0EF41C: "center",  # 記錄
    0x0EF428: "center",  # 背景音樂
    0x0EF42D: "center",  # 操作
    0x0EF433: "center",  # 索敵
    0x0EF43A: "center",  # 天候
    0x0EF441: "center",  # 系統
    0x0EF446: "center",  # 警報
    0x0EF456: "center",  # 讀取 (standard mode)
    0x0EF47E: "center",  # 開戰 (standard mode)
    0x0EF485: "center",  # 編輯
    # Record submenu & Quit/Confirm buttons (truly centered!)
    0x0EF247: "center",  # 結束
    0x0EF250: "center",  # 取消
    # Production dialog ($00F76C), including the variant with units to deploy.
    0x0EF24D: "center",  # 生產 (dialog title and action)
    0x0EF266: "center",  # 配置
    0x0EF253: "center",  # 結束 (Record menu bottom row — fixes 圖2!)
    0x0EF34F: "center",  # 執行
    0x0EF354: "center",  # 取消
    0x0EF359: "center",  # 設定
    0x0EF35D: "center",  # 清除
    0x0EF362: "center",  # 確認
    0x0EF423: "center",  # 記錄 (title)
    0x0EF452: "center",  # 讀取
    0x0EF45B: "center",  # 存檔
    0x0EF45F: "center",  # 投降 (title)
    0x0EF463: "center",  # 投降
    # Unit command popup buttons ($0EF27E..$0EF2FA) — symmetric left/right margin in highlight bar!
    **{a: "center" for a in (
        0x0EF27E, 0x0EF283, 0x0EF286, 0x0EF28B, 0x0EF28E, 0x0EF293, 0x0EF297, 0x0EF29C,
        0x0EF2A1, 0x0EF2A6, 0x0EF2A9, 0x0EF2AD, 0x0EF2B0, 0x0EF2B5, 0x0EF2BA, 0x0EF2BE,
        0x0EF2C3, 0x0EF2C8, 0x0EF2CB, 0x0EF2D0, 0x0EF2D5, 0x0EF2D9, 0x0EF2DC, 0x0EF2DF,
        0x0EF2E2, 0x0EF2E6, 0x0EF2EA, 0x0EF2EE, 0x0EF2F3, 0x0EF2F7, 0x0EF2FA,
    )},
    # Status Overview
    0x0EF5B2: "right",   # 積水： (sits tight next to 通常)
    0x0EF5B9: "right",   # 作戰 (joined with 目標 -> 作戰目標)
    0x0EF5BC: "left",    # 目標
    0x0EF5C1: "center",  # 佔領狀態 (FIXED: "center" not "centre"!)
    # Unit Specs weapon table vertical headers (centered in each 1-cell column)
    **{a: "right" for a in SMALL_STRING_ADDRS},
}

# Main menu 8x8 strings ($0EF12F..$0EF16A) -> tall 2-row (42px) proportional Traditional Chinese!
MAIN_MENU_8X8 = [
    (0x0EF12F, 8,  "繼續遊戲", "left"),
    (0x0EF138, 8,  "標準模式", "left"),
    (0x0EF141, 8,  "戰役模式", "left"),
    (0x0EF150, 13, "A鍵確認　C鍵副選單", "left"),
    (0x0EF15E, 13, "A鍵副選單　C鍵確認", "left"),
]

# 4+ byte 8x8 UI labels & table headers -> tokenized proportional Traditional Chinese!
UI_4BYTE_8X8 = [
    (0x0EF19B, 4,  "移動：", "right"),
    (0x0EF1A0, 4,  "燃料：", "right"),
    (0x0EF1A5, 4,  "燃料：", "right"),
    (0x0EF1AA, 4,  "經驗：", "right"),
    (0x0EF1AF, 4,  "部隊",   "center"),
    (0x0EF1C6, 4,  "部隊",   "center"),
    (0x0EF1D6, 4,  "搭載",   "center"),
    (0x0EF44B, 6,  "配樂",   "center"),
    (0x0EF54B, 4,  "部隊",   "center"),
]

# 2-3 byte 8x8 short labels & table headers -> 2-byte $99 token (works in BOTH Planes and Sprites!)
UI_SHORT_8X8 = [
    (0x0EF18F, 3, "經驗", "left"),    # EXP (HUD)
    (0x0EF197, 3, "耐久", "left"),    # DMP (HUD)
    (0x0EF1B8, 3, "戰力", "left"),    # POW (Attack popup — left-aligned over value!)
    (0x0EF1BE, 2, "編號", "center"),  # No (Unit list)
    (0x0EF1C1, 2, "類型", "center"),  # Tp (Unit list)
    (0x0EF1CB, 2, "數量", "center"),  # Nn (Unit list)
    (0x0EF1D2, 3, "燃料", "center"),  # GAS (Unit list)
    (0x0EF1DB, 3, "狀態", "center"),  # Cnd (Unit list)
    (0x0EF1DF, 3, "搭載中", "center"),  # TRN (Unit list)
    (0x0EF1E3, 3, "已補給", "center"),  # SPL (Unit list)
    (0x0EF1EF, 3, "可行動", "center"),  # GO (Unit list)
    (0x0EF1F3, 3, "未配置", "center"),  # ALT (Unit list)
    (0x0EF5E2, 3, "期限：", "left"),  # END (Status bottom-left, tight next to date)
    (0x0EF5E6, 3, "合計", "center"),  # ALL (Status bottom-right)
    (0x0EF615, 3, "合計", "center"),  # ALL (Dev screen)
    # 8x8 unit status; the 16x16 turn screen redirects this address to 期限.
    (0x0EF1E7, 3, "已行動", "center"),  # END (Unit list)
]

# Battle screen 7-byte 8x8 strings (normal-spacing centered Chinese!)
BATTLE_8X8_LABELS = [
    (0x0EF1FA, 7, "攻擊力"),
    (0x0EF202, 7, "防禦力"),
    (0x0EF20A, 7, "地形修正"),
    (0x0EF212, 7, "總計"),
    (0x0EF21A, 7, "命中率"),
    (0x0EF222, 7, "轟炸"),
    (0x0EF22A, 7, "經驗值"),
    (0x0EF232, 7, "總計"),
    (0x0EF23A, 7, "經驗值"),
]

# Sound menu music track names ($0236D2..$02376A, 8 entries x 18 tiles, left-aligned Traditional Chinese)
MUSIC_8X8_LABELS = [
    (0x0236D2, 18, "德意志和平進行曲"),
    (0x0236E5, 18, "高地少年進行曲"),
    (0x0236F8, 18, "俄羅斯和平進行曲"),
    (0x02370B, 18, "美軍砲兵進行曲"),
    (0x02371E, 18, "馬賽進行曲"),
    (0x023731, 18, "義大利和平進行曲"),
    (0x023744, 18, "光榮之日"),
    (0x023757, 18, "無"),
]

# Sizing presets (Rev 6: Unified Source Han family — NotoSansTC-VF Weight 750 across 8x8 & 16x16,
# NotoSansTC-VF Black 900 for unit/weapon/terrain big titles, SourceHanSerifTC-Heavy 900 for war headlines!)
WIN_SIZES = {
    "big":         dict(face=FONT_NOTO_VF,   weight=750,  top=2, bottom=15, max_cap=10.1, xscale=0.94),
    "mid":         dict(face=FONT_NOTO_VF,   weight=750,  top=2, bottom=14, max_cap=9.2,  xscale=0.92),
    "small":       dict(face=FONT_NOTO_VF,   weight=700,  top=3, bottom=14, max_cap=8.4,  xscale=0.92),
    "serif_heavy": dict(face=FONT_SERIF_HVY, weight=None, top=2, bottom=16, max_cap=10.6, xscale=0.95),
    # Fixed 16x16 standalone ASCII/digits (39. 9. 1, unit specs numbers, ON, OFF): NotoSansTC-VF 750!
    "fixed16":     dict(face=FONT_NOTO_VF,   weight=750,  top=2, bottom=14, max_cap=9.2,  xscale=0.92),
    # Standalone 8x8 ASCII/digits (X=27, $10000, MOV:, 10u, 25): NotoSansTC-VF 750 matching strip8!
    "8x8":         dict(face=FONT_NOTO_VF,   weight=750,  top=1, bottom=7,  max_cap=5.4,  xscale=0.94),
}

_font_cache = {}
_raster_cache = {}


def get_font(path, px, weight=None):
    key = (path, px, weight)
    if key not in _font_cache:
        f = ImageFont.truetype(path, px)
        if weight is not None:
            f.set_variation_by_axes([weight])
        _font_cache[key] = f
    return _font_cache[key]


def win_rasterize(face, chars, px=RENDER_PX, weight=None):
    font = get_font(face, px, weight=weight)
    ascent, _descent = font.getmetrics()
    for ch in chars:
        key = (face, weight, px, ch)
        if key in _raster_cache:
            continue
        adv = float(font.getlength(ch))
        if ch in (" ", "\u3000"):
            _raster_cache[key] = (0, 0, b"", 0.0, 0.0, adv)
            continue
        mask, offset = font.getmask2(ch, mode="L")
        w, h = mask.size
        if w == 0 or h == 0:
            _raster_cache[key] = (0, 0, b"", 0.0, 0.0, adv)
            continue
        left = float(offset[0])
        top = float(ascent - offset[1])
        _raster_cache[key] = (w, h, bytes(mask), left, top, adv)
    return {ch: _raster_cache[(face, weight, px, ch)] for ch in chars}


def resample_alpha(src, tw, th):
    w, h, d = src
    if w <= 0 or h <= 0 or tw <= 0 or th <= 0:
        return [[0] * max(1, tw) for _ in range(max(1, th))]
    im = Image.frombytes("L", (w, h), d)
    res = im.resize((tw, th), Image.Resampling.BOX if (tw <= w and th <= h) else Image.Resampling.BILINEAR)
    px = res.tobytes()
    return [list(px[y * tw:(y + 1) * tw]) for y in range(th)]


def draw_alpha(src, x, y, w_cols, rows, scale, xscale=None):
    w, h, d = src
    tw = max(1, round(w * (xscale if xscale is not None else scale)))
    th = max(1, round(h * scale))
    grid = resample_alpha((w, h, d), tw, th)
    alpha = [bytearray(w_cols) for _ in range(rows)]
    for yy in range(th):
        cy = y + yy
        if 0 <= cy < rows:
            arow = alpha[cy]
            grow = grid[yy]
            for xx in range(tw):
                cx = x + xx
                if 0 <= cx < w_cols:
                    v = grow[xx]
                    if v > arow[cx]:
                        arow[cx] = v
    return alpha


def alpha_to_bit_cols(alpha_rows, threshold=80):
    rows = len(alpha_rows)
    w_cols = len(alpha_rows[0]) if rows else 0
    cols = [0] * w_cols
    for y in range(rows):
        arow = alpha_rows[y]
        bit = 1 << y
        for x in range(w_cols):
            if arow[x] >= threshold:
                cols[x] |= bit
    return cols


def win_metrics(size):
    sz = WIN_SIZES[size]
    g = win_rasterize(sz["face"], ["H", "g", "j", "p", "q", "y"], weight=sz["weight"])
    cap = g["H"][4]
    desc = max(v[1] - v[4] for c, v in g.items() if c != "H" and v and v[1])
    room = sz["bottom"] + 1 - sz["top"]
    s = min(sz["max_cap"] / cap, room / (cap + desc))
    base = sz["bottom"] + 1 - desc * s
    return s, base, sz["xscale"]


def win_compose(face, text, weight=None):
    g = win_rasterize(face, list(text), weight=weight)
    if any(g[c] is None for c in text):
        return None
    pen, boxes = 0.0, []
    for c in text:
        w, h, d, left, top, adv = g[c]
        if h:
            boxes.append((round(pen + left), round(top), w, h, d))
        pen += adv
    if not boxes:
        return None
    x0 = min(b[0] for b in boxes)
    x1 = max(b[0] + b[2] for b in boxes)
    t = max(b[1] for b in boxes)
    b = min(b[1] - b[3] for b in boxes)
    w, h = x1 - x0, t - b
    out = bytearray(w * h)
    for bx, bt, bw, bh, d in boxes:
        for y in range(bh):
            o = (t - bt + y) * w + bx - x0
            for x in range(bw):
                if d[y * bw + x] > out[o + x]:
                    out[o + x] = d[y * bw + x]
    return w, h, bytes(out), float(x0), float(t), pen


class AATextFont(dict):
    spaced = True

    def __init__(self, size, fallback):
        super().__init__()
        self.size = size
        self._fallback = fallback
        self._aa = {}
        self._sz = WIN_SIZES[size]
        self._s, self._base, self._xs = win_metrics(size)
        sp = win_rasterize(self._sz["face"], [" "], weight=self._sz["weight"])[" "]
        self.space = max(1, round((sp[5] if sp else 0.28 / self._s) * self._s * self._xs))

    def _ensure(self, ch):
        if super().__contains__(ch):
            return
        if ch == "\u3000":
            slot = 16 if self.size in ("big", "serif_heavy") else (13 if self.size == "mid" else 10)
            self[ch] = [0] * slot
            self._aa[ch] = [ZERO_COL_64] * (slot * SCALE)
            return
        v = win_rasterize(self._sz["face"], [ch], weight=self._sz["weight"]).get(ch)
        if v is None or not v[1]:
            if ch in self._fallback:
                one = list(self._fallback[ch]) + [0]
                aa_cols = []
                for c in one:
                    col_bytes = bytes(255 if ((c >> (y // SCALE)) & 1) else 0 for y in range(16 * SCALE))
                    aa_cols.extend([col_bytes] * SCALE)
                self[ch] = one
                self._aa[ch] = aa_cols
                return
            self[ch] = [0] * self.space
            self._aa[ch] = [ZERO_COL_64] * (self.space * SCALE)
            return
        w, h, d, left, top, adv = v
        s, base, xs = self._s, self._base, self._xs
        raw_slot = max(1, round(adv * s * xs))
        eff_xs = xs
        if self.size in ("big", "serif_heavy") and raw_slot > 16 and ord(ch) > 0x2000:
            eff_xs = xs * (16.0 / raw_slot)
            slot = 16
        else:
            slot = raw_slot
        a1 = draw_alpha((w, h, d), round(left * s * eff_xs), round(base - top * s), slot, 16, s, xscale=s * eff_xs)
        one = alpha_to_bit_cols(a1, threshold=80)
        a4 = draw_alpha((w, h, d), round(left * s * eff_xs * SCALE), round((base - top * s) * SCALE),
                        slot * SCALE, 16 * SCALE, s * SCALE, xscale=s * eff_xs * SCALE)
        aa_cols = [bytes(a4[y][x] for y in range(16 * SCALE)) for x in range(slot * SCALE)]
        if not any(one):
            br = int(round(base)) - 1
            one = [
                (1 << br) if any(max(aa_cols[i * SCALE + k]) >= 100 for k in range(SCALE)) else 0
                for i in range(slot)
            ]
        self[ch] = one
        self._aa[ch] = aa_cols

    def __getitem__(self, ch):
        self._ensure(ch)
        return super().__getitem__(ch)

    def __contains__(self, ch):
        return True

    def aa_cols(self, ch):
        self._ensure(ch)
        return self._aa[ch]


class AACol(int):
    def __new__(cls, value, aa_4cols):
        o = int.__new__(cls, value)
        o.aa = aa_4cols
        return o


CELLS_AA = {}  # cell32 -> {q4: (count, aux_base)}
ZERO_COL_64 = bytes(16 * SCALE)


def aa_quarters_from_cols(aa_cols_64):
    side = 8 * SCALE
    out = []
    for ox, oy in QUARTERS:
        buf = bytearray(side * side)
        for y in range(side):
            sy = oy * SCALE + y
            row_off = y * side
            for x in range(side):
                buf[row_off + x] = aa_cols_64[ox * SCALE + x][sy]
        out.append(bytes(buf))
    return tuple(out)


def add_cell_aa(cell32, aa_cols_64, aux_base=0):
    cell32 = bytes(cell32)
    if not any(cell32):
        return
    q4 = aa_quarters_from_cols(aa_cols_64)
    bucket = CELLS_AA.setdefault(cell32, {})
    prev = bucket.get(q4)
    if prev is None:
        bucket[q4] = (1, aux_base)
    else:
        bucket[q4] = (prev[0] + 1, aux_base if aux_base else prev[1])


def hd_alpha_grid(size, ch, width, centre, max_width=None):
    """Returns (alpha_grid, x0_ink, adv_px) or None."""
    sz = WIN_SIZES[size]
    face = sz["face"]
    s, base, xs = win_metrics(size)
    if len(ch) > 1:
        v = win_compose(face, ch, weight=sz["weight"])
    else:
        v = win_rasterize(face, [ch], weight=sz["weight"]).get(ch)
    if v is None or not v[1]:
        return None
    w, h, d, left, top, adv = v
    rows = (8 if size == "8x8" else 16) * SCALE
    k = s * SCALE
    above, below = top * k, (h - top) * k
    if above > base * SCALE:
        k *= base * SCALE / above
    if below > 0 and (h - top) * k > rows - base * SCALE:
        k *= (rows - base * SCALE) / ((h - top) * k)
    kx = k * xs
    if max_width and w * kx > max_width * SCALE:
        kx = max_width * SCALE / w
    tw = max(1, round(w * kx))
    if tw > width * SCALE - 2:
        kx *= (width * SCALE - 2) / tw
        tw = max(1, round(w * kx))
    x = round(centre * SCALE - tw / 2)
    x = min(max(0, x), width * SCALE - tw)
    y = round(base * SCALE - top * k)
    grid = draw_alpha((w, h, d), x, y, width * SCALE, rows, k, xscale=kx)
    # Tight proportional advance for VDP reflow (with natural side bearing)
    pad = 2 if size == "8x8" else 4
    adv_px = max(tw + pad, round(adv * kx))
    # Clamp x0 and adv so x0 + adv <= width*SCALE
    x0 = max(0, x - (pad // 2))
    adv_px = min(adv_px, width * SCALE - x0)
    adv_px = min(63, max(4, adv_px))
    x0 = min(63, max(0, x0))
    return grid, x0, adv_px


def ascii_cls(ch):
    """Classify ASCII char for VDP reflow rules:
      0 = letters (bridgeable across spaces for phrases like 'PAX GERMANA')
      1 = digits & unit suffixes 'u h R H %' (never bridge across spaces -> '37  32' stays separate!)
      2 = bridgeable punct '. $ - /' (bridges across spaces for dates '39. 9. 1' and '$ 10000')
      3 = terminator punct ': =' (never bridges across spaces -> 'MOV:  5' stays separate!)
    """
    if ("0" <= ch <= "9") or ch in "uhRH%":
        return 1
    if ch in ".$-/":
        return 2
    if ch in ":=":
        return 3
    return 0


def adtext_cell(px):
    data = bytearray()
    for ox, oy in QUARTERS:
        for y in range(oy, oy + 8):
            data.append(sum(px[y][ox + x] << (7 - x) for x in range(8)))
    return bytes(data)


# ---- Proportional Strip Renderers (kind 7) with Tight Roman Numeral Kerning -------

def draw_tight_text(im, text, font, x0, y0, pad_roman=2):
    """Draw text onto grayscale Image `im`, trimming excessive full-width side bearings on Ⅰ..Ⅹ!"""
    dr = ImageDraw.Draw(im)
    pen = float(x0)
    for ch in text:
        if ch in ROMAN_SET:
            mask, offset = font.getmask2(ch, mode="L")
            mw, mh = mask.size
            if mw > 0 and mh > 0:
                glyph_im = Image.frombytes("L", (mw, mh), bytes(mask))
                px = round(pen + pad_roman)
                py = round(y0 + offset[1])
                # Composite max alpha
                im.paste(glyph_im, (px, py), glyph_im)
                pen += mw + pad_roman * 2
                continue
        dr.text((round(pen), round(y0)), ch, fill=255, font=font)
        pen += font.getlength(ch)
    return pen - x0


def measure_tight_text(text, font, pad_roman=2):
    w = 0.0
    for ch in text:
        if ch in ROMAN_SET:
            mask, _ = font.getmask2(ch, mode="L")
            if mask.size[0] > 0:
                w += mask.size[0] + pad_roman * 2
                continue
        w += font.getlength(ch)
    return w


def render_strip_8x8(text, n_tiles=8, align="left"):
    """Render proportional 8-bit AA strip into n_tiles x (32x32) slices using Sarasa SemiBold 600."""
    W = n_tiles * 32
    H = 32
    px_size = 28
    font = get_font(FONT_NOTO_VF, px_size, weight=750)
    tw = measure_tight_text(text, font, pad_roman=1)
    max_w = W - 6
    if tw > max_w:
        px_size = max(16, int(px_size * (max_w / tw)))
        font = get_font(FONT_NOTO_VF, px_size, weight=750)
        tw = measure_tight_text(text, font, pad_roman=1)
    im = Image.new("L", (W, H), 0)
    dr = ImageDraw.Draw(im)
    bbox = dr.textbbox((0, 0), text, font=font)
    th = bbox[3] - bbox[1]
    if align == "center":
        x0 = round((W - tw) / 2)
    elif align == "right":
        x0 = max(0, round(W - tw) - 2)
    else:
        x0 = 2
    y0 = round((H - th) / 2) - bbox[1]
    draw_tight_text(im, text, font, x0, y0, pad_roman=1)
    raw = im.tobytes()
    slices = []
    for k in range(n_tiles):
        buf = bytearray(32 * 32)
        for y in range(32):
            src_off = y * W + k * 32
            buf[y * 32:(y + 1) * 32] = raw[src_off:src_off + 32]
        slices.append(bytes(buf))
    return slices


def render_tall_strip_8x8(text, n_tiles=8, align="left", px_size=42):
    """Render a 2-tile-tall (64px high) Main Menu strip using NotoSansTC-VF 750 at 42px
    (matching 16x16 menu visual weight & size!), sliced into top (stype=4) and bottom (stype=5).
    """
    W, H = n_tiles * 32, 64
    font = get_font(FONT_NOTO_VF, px_size, weight=750)
    tw = measure_tight_text(text, font, pad_roman=1)
    max_w = W - 8
    if tw > max_w:
        px_size = max(24, int(px_size * (max_w / tw)))
        font = get_font(FONT_NOTO_VF, px_size, weight=750)
        tw = measure_tight_text(text, font, pad_roman=1)
    im = Image.new("L", (W, H), 0)
    dr = ImageDraw.Draw(im)
    rb = dr.textbbox((0, 0), "戰役開戰年份：1939", font=font)
    y0 = round((H - (rb[3] - rb[1])) / 2) - rb[1]
    x0 = round((W - tw) / 2) if align == "center" else 2
    draw_tight_text(im, text, font, x0, y0, pad_roman=1)
    raw = im.tobytes()
    top_slices, bot_slices = [], []
    for k in range(n_tiles):
        tbuf = bytearray(32 * 32)
        bbuf = bytearray(32 * 32)
        for y in range(32):
            t_off = y * W + k * 32
            b_off = (y + 32) * W + k * 32
            tbuf[y * 32:(y + 1) * 32] = raw[t_off:t_off + 32]
            bbuf[y * 32:(y + 1) * 32] = raw[b_off:b_off + 32]
        top_slices.append(bytes(tbuf))
        bot_slices.append(bytes(bbuf))
    return top_slices, bot_slices


def render_column_strip_8x8(parts, n_tiles=11):
    """Render an 8x8 token strip with exact per-column tile placement:
    parts = [(start_tile, span_tiles, align, text), ...].
    """
    W, H = n_tiles * 32, 32
    font = get_font(FONT_NOTO_VF, 28, weight=750)
    im = Image.new("L", (W, H), 0)
    dr = ImageDraw.Draw(im)
    rb = dr.textbbox((0, 0), "PzKw09戰", font=font)
    y0 = round((H - (rb[3] - rb[1])) / 2) - rb[1]
    for st, span, align, text in parts:
        tw = measure_tight_text(text, font, pad_roman=1)
        bx = st * 32
        bw = span * 32
        x0 = bx + round((bw - tw) / 2) if align == "center" else (bx + 2)
        draw_tight_text(im, text, font, x0, y0, pad_roman=1)
    raw = im.tobytes()
    slices = []
    for k in range(n_tiles):
        buf = bytearray(32 * 32)
        for y in range(32):
            src_off = y * W + k * 32
            buf[y * 32:(y + 1) * 32] = raw[src_off:src_off + 32]
        slices.append(bytes(buf))
    return slices


def render_strip_16x16(text, use_serif=False, align="left"):
    """Render proportional 8-bit AA 16x16 BIG TITLE strip into 512x64 (16 top + 16 bottom 32x32 slices).
    Units/Weapons/Terrain/Armies use NotoSansTC-VF Black 900 with tight Roman numerals;
    Scenarios use SourceHanSerifTC-Heavy 900.
    """
    W, H = 512, 64
    px_size = 52 if use_serif else 48
    font = get_font(FONT_SERIF_HVY, px_size) if use_serif else get_font(FONT_NOTO_VF, px_size, weight=900)
    tw = measure_tight_text(text, font, pad_roman=2)
    max_w = W - 16
    if tw > max_w:
        px_size = max(28, int(px_size * (max_w / tw)))
        font = get_font(FONT_SERIF_HVY, px_size) if use_serif else get_font(FONT_NOTO_VF, px_size, weight=900)
        tw = measure_tight_text(text, font, pad_roman=2)
    im = Image.new("L", (W, H), 0)
    dr = ImageDraw.Draw(im)
    bbox = dr.textbbox((0, 0), text, font=font)
    th = bbox[3] - bbox[1]
    x0 = round((W - tw) / 2) if align == "center" else 8
    y0 = round((H - th) / 2) - bbox[1]
    draw_tight_text(im, text, font, x0, y0, pad_roman=2)
    raw = im.tobytes()
    top_slices, bot_slices = [], []
    for k in range(16):
        tbuf = bytearray(32 * 32)
        bbuf = bytearray(32 * 32)
        for y in range(32):
            t_off = y * W + k * 32
            b_off = (y + 32) * W + k * 32
            tbuf[y * 32:(y + 1) * 32] = raw[t_off:t_off + 32]
            bbuf[y * 32:(y + 1) * 32] = raw[b_off:b_off + 32]
        top_slices.append(bytes(tbuf))
        bot_slices.append(bytes(bbuf))
    return top_slices, bot_slices


def encode_token(tid, total_len=8):
    """Encode string ID (0..4095) into [MARKER, HI, LO, CHK, SPACE(0x14)...] bytes."""
    assert 0 <= tid < 4096 and total_len >= 4
    hi = TOK_DIGIT_BASE + (tid >> 6)
    lo = TOK_DIGIT_BASE + (tid & 63)
    chk = TOK_DIGIT_BASE + ((tid * 17 + 29) & 63)
    return bytes([TOK_MARKER_CODE, hi, lo, chk]) + bytes([0x14] * (total_len - 4))


def encode_short_token(sid, total_len):
    """Encode short label ID (0..63) into [SHORT(0x99), IDX, SPACE(0x14)...] bytes."""
    assert 0 <= sid < 64 and total_len >= 2
    return bytes([TOK_SHORT_CODE, TOK_DIGIT_BASE + sid]) + bytes([0x14] * (total_len - 2))


def collect_token_symbols(jp):
    tok5 = []
    tok6 = []
    pairs = [(TOK_DIGIT_BASE + v, v) for v in range(64)] + [(TOK_MARKER_CODE, 64), (TOK_SHORT_CODE, 65)]
    for code, sym in pairs:
        m8 = bytes(jp[FONT8_BASE + code * 8:FONT8_BASE + code * 8 + 8])
        m8_inv = bytes(255 - b for b in m8)
        tok5.append((m8, sym))
        tok5.append((m8_inv, 0x80 | sym))
        if sym <= 64:
            m16 = bytes(jp[0x03C86A + code * 32:0x03C86A + code * 32 + 32])
            m16_inv = bytes(255 - b for b in m16)
            tok6.append((m16 + b"\x00", sym))
            tok6.append((m16_inv + b"\x00", 0x80 | sym))
    return tok5, tok6


def collect_fixed_16x16(jp):
    codes = dict(tr.FIXED_CODES)
    for code, ch in adtext.load_charmap().items():
        if 0x9B <= code < 0xA8 or ch in SYMBOLS:
            codes[ch] = code
    for ch, code in codes.items():
        if ch == " ":
            continue
        plain = unicodedata.normalize("NFKC", ch)
        px = adtext.glyph_bits(jp, code)
        cols = [sum(px[y][x] << y for y in range(16)) for x in range(16)]
        ink = [x for x, c in enumerate(cols) if c]
        if not ink:
            continue
        res = hd_alpha_grid("fixed16", plain, 16, 8.0,
                            max_width=14.0 if len(plain) > 1 else None)
        if res is None:
            continue
        grid, x0, adv_px = res
        aux_base = 0
        if len(plain) == 1 and plain.isascii() and (plain.isalnum() or plain in ".:=-/%$"):
            cls = ascii_cls(plain)
            aux_base = 0x8000 | (cls << 12) | (adv_px << 6) | x0
        aa_cols = [bytes(grid[y][x] for y in range(16 * SCALE)) for x in range(16 * SCALE)]
        add_cell_aa(adtext_cell(px), aa_cols, aux_base=aux_base)


def collect_8x8_aa(jp):
    """Render standalone 8x8 ASCII/digits/symbols directly with SarasaUiTC-SemiBold 27px
    at the EXACT same scale (1.00x) and vertical baseline as render_strip_8x8, so single-char
    numbers/English are 100% visually identical to text inside Chinese/English unit strips!
    """
    shapes = {}  # key8 -> (tex1024, aux)
    chars = adtext.load_charmap()
    font27 = get_font(FONT_NOTO_VF, 28, weight=750)
    # Match render_strip_8x8 baseline using a representative mixed string 'PzKw09'
    ref_im = Image.new("L", (128, 32), 0)
    ref_dr = ImageDraw.Draw(ref_im)
    rb = ref_dr.textbbox((0, 0), "PzKw09戰", font=font27)
    base_y0 = round((32 - (rb[3] - rb[1])) / 2) - rb[1]

    for code in range(0xA8):
        ch = chars[code]
        if ch == "\u3000" or ch in FONT8_SKIP:
            continue
        if 0x49 <= code <= 0x9A:
            continue
        key = bytes(jp[FONT8_BASE + code * 8:FONT8_BASE + code * 8 + 8])
        if not any(key):
            continue
        plain = unicodedata.normalize("NFKC", ch)
        if ch in SYMBOLS or len(plain) > 1:
            res = hd_alpha_grid("8x8", plain, 8, 4.0, max_width=7.2)
            if res is None:
                continue
            grid, x0, adv_px = res
            tex = bytes(v for row in grid for v in row)
            inv_tex = bytes(255 - v for v in tex)
            shapes.setdefault(key, (tex, 0))
            shapes.setdefault(bytes(255 - b for b in key), (inv_tex, 0))
            continue

        # Direct 1:1 SarasaUiTC-SemiBold 27px rasterization (identical to render_strip_8x8!)
        adv_f = font27.getlength(plain)
        adv_px = max(4, min(30, round(adv_f)))
        im = Image.new("L", (32, 32), 0)
        dr = ImageDraw.Draw(im)
        x0 = max(0, round((32 - adv_px) / 2))
        dr.text((x0, base_y0), plain, fill=255, font=font27)
        tex = im.tobytes()
        inv_tex = bytes(255 - v for v in tex)
        aux_norm = 0
        aux_inv = 0
        if plain.isascii() and (plain.isalnum() or plain in ".:=-/%$"):
            cls = ascii_cls(plain)
            aux_norm = 0x8000 | (cls << 12) | (adv_px << 6) | x0
            aux_inv  = 0x8000 | 0x4000 | (cls << 12) | (adv_px << 6) | x0
        shapes.setdefault(key, (tex, aux_norm))
        shapes.setdefault(bytes(255 - b for b in key), (inv_tex, aux_inv))
    return shapes


def build_graphic_hd_full(jp, g, text, serif_glyphs):
    """Repack title subtitle in 1x AND emit 4x HD kind-0 full-art tiles using SourceHanSerifTC-Bold 700."""
    addr = g["addr"]
    tiles, end = nemesis.unpack(jp, addr)
    tiles = bytearray(tiles)
    w, h = g["cols"] * 8, g["rows"] * 8
    cols = tr.set_text(text, serif_glyphs, tr.BRIEF_SPACE)
    if len(cols) + ("shadow" in g) > w:
        sys.exit(f"{g['name']}: {text!r} is {len(cols)} px, area {w} px")
    px = [[0] * w for _ in range(h)]
    x0 = (w - len(cols)) // 2
    for layer, dx in ((g.get("shadow"), 1), (g["ink"], 0)):
        if layer is None:
            continue
        for x, c in enumerate(cols):
            for y in range(16):
                if (c >> y) & 1 and g["top"] + y + dx < h:
                    px[g["top"] + y + dx][x0 + x + dx] = layer

    W4, H4 = w * SCALE, h * SCALE
    px_size = 44
    tracking = 8
    font = get_font(FONT_SERIF_BD, px_size)
    char_ws = [font.getlength(ch) for ch in text]
    tw = sum(char_ws) + tracking * max(0, len(text) - 1)
    if tw > W4 - 16:
        scale_f = (W4 - 16) / tw
        px_size = max(24, int(px_size * scale_f))
        tracking = max(2, int(tracking * scale_f))
        font = get_font(FONT_SERIF_BD, px_size)
        char_ws = [font.getlength(ch) for ch in text]
        tw = sum(char_ws) + tracking * max(0, len(text) - 1)
    im = Image.new("L", (W4, H4), 0)
    dr = ImageDraw.Draw(im)
    bbox = dr.textbbox((0, 0), text, font=font)
    th = bbox[3] - bbox[1]
    hx = round((W4 - tw) / 2)
    hy0 = round((g["top"] * SCALE) + (16 * SCALE - th) / 2) - bbox[1] - 1
    for ch, cw in zip(text, char_ws):
        dr.text((round(hx), hy0), ch, fill=255, font=font)
        hx += cw + tracking
    mask4 = im.tobytes()

    hd_canvas = bytearray(W4 * H4)
    sh = g.get("shadow")
    ink = g["ink"]
    if sh is not None:
        dsh = 2
        for y in range(H4 - dsh):
            for x in range(W4 - dsh):
                if mask4[y * W4 + x] >= 150:
                    hd_canvas[(y + dsh) * W4 + (x + dsh)] = sh
    for i, v in enumerate(mask4):
        if v >= 135:
            hd_canvas[i] = ink

    full_hd = {}
    for k in range(g["cols"] * g["rows"]):
        if g["order"] == "rows":
            tx, ty = k % g["cols"], k // g["cols"]
        else:
            tx, ty = k // g["rows"], k % g["rows"]
        t = (g["first"] + k) * 32
        tile32 = bytes((px[ty * 8 + y][tx * 8 + x] << 4) | px[ty * 8 + y][tx * 8 + x + 1]
                       for y in range(8) for x in range(0, 8, 2))
        tiles[t:t + 32] = tile32
        if any(tile32):
            buf = bytearray(32 * 32)
            for y in range(32):
                src_off = (ty * 32 + y) * W4 + tx * 32
                buf[y * 32:(y + 1) * 32] = hd_canvas[src_off:src_off + 32]
            full_hd[tile32] = bytes(buf)

    return nemesis.pack(tiles), end, full_hd


def cjk_wrap(text, glyphs, width, space=tr.SPACE_WIDTH):
    NO_LINE_START = set("，。、：；！？）」』》〉】.,:;!?)]}")
    rows = []
    line = ""
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch.isascii() and (ch.isalnum() or ch in "-./%"):
            j = i + 1
            while j < n and text[j].isascii() and (text[j].isalnum() or text[j] in "-./%"):
                j += 1
            tok = text[i:j]
            i = j
        else:
            tok = ch
            i += 1
        if tok == " " and not line:
            continue
        cand = line + tok
        if len(tr.set_text(cand, glyphs, space)) <= width:
            line = cand
        else:
            if tok in NO_LINE_START and line:
                if len(line) > 1:
                    rows.append(line[:-1].rstrip())
                    line = line[-1] + tok
                else:
                    rows.append(line)
                    line = tok
            else:
                if line:
                    rows.append(line.rstrip())
                line = tok.lstrip()
    if line:
        rows.append(line.rstrip())
    return rows


def style_c_brief_rows(en, body_glyphs, title_glyphs):
    """Style-C briefing formatter: `^` centered headlines use SourceHanSerifTC-Heavy 900,
    while body paragraphs use `mid` size (82% Sarasa Bold 700) for clear visual hierarchy!
    """
    width = tr.BRIEF_CELLS * 16

    def rows_of(items):
        rows = []
        for item in items:
            if item == "":
                rows.append(None)
            elif item.startswith("^"):
                cols = tr.set_text(item[1:].strip(), title_glyphs, tr.BRIEF_SPACE)
                if len(cols) > width:
                    raise ValueError(f"centred row too long ({len(cols)} px): {item!r}")
                rows.append([0] * ((width - len(cols)) // 2) + cols)
            else:
                rows += [tr.set_text(line, body_glyphs, tr.BRIEF_SPACE)
                         for line in cjk_wrap(item, body_glyphs, width, tr.BRIEF_SPACE)]
        return rows

    rows = []
    for i, item in enumerate(en):
        if item == "<page>":
            rows += [None] * (-len(rows) % tr.BRIEF_PAGE)
        elif item == "<keep>":
            rest = rows_of([x for x in en[i + 1:] if x not in ("<page>", "<keep>")])
            if len(rows) % tr.BRIEF_PAGE + len(rest) > tr.BRIEF_PAGE:
                rows += [None] * (-len(rows) % tr.BRIEF_PAGE)
        else:
            para = rows_of([item])
            if item and len(para) > 1 and len(rows) % tr.BRIEF_PAGE == tr.BRIEF_PAGE - 1:
                rows += [None] * (-len(rows) % tr.BRIEF_PAGE)
            rows += para
    return rows


def apply_victory_date_zhtw(rom, mid_font, small_font, ext):
    """Turn screen:
    - Campaign mode ($CC38 == 0): 3 rows — 現在 / 大勝 (date or '已過期') / 期限 (row 21).
    - Standard mode ($CC38 != 0): original 2 rows — 現在 / 期限 (row 18), no empty gap!
    """
    assert rom[tr.VICTORY_SITE:tr.VICTORY_SITE + len(tr.VICTORY_ORIG)] == tr.VICTORY_ORIG
    assert rom[tr.END_ROW_SITE - 2:tr.END_ROW_SITE + 4] == bytes.fromhex(f"43F9 {tr.END_ROW_ORIG:08X}")
    rom[tr.VICTORY_SITE:tr.VICTORY_SITE + len(tr.VICTORY_ORIG)] = bytes.fromhex(
        f"4EB9 {tr.VICTORY:08X} 588F 4E71 4E71"
    )
    # 3 cells right-aligned at column 14 (exact same width & alignment as NOW='現在' and END='期限'!)
    cells_cnt = 3
    col = 14 - 2 * cells_cnt
    row18 = tr.END_ROW_ORIG - 0x10 + 2 * col
    vcode_tmpl = (
        "21EF 0004 CC14"          # 0x00: move.l 4(a7),$CC14.w
        "4A38 CC38"               # 0x06: tst.b  $CC38.w            (1 = standard mode)
        "665C"                    # 0x0A: bne.s  done             (0x68 - 0x0C = 0x5C)
        "7E00"                    # 0x0C: moveq  #0,d7
        "1E38 CC2F"               # 0x0E: move.b $CC2F.w,d7         (great-victory days left)
        "672E"                    # 0x12: beq.s  expired          (0x42 - 0x14 = 0x2E)
        "5547"                    # 0x14: subq.w #2,d7
        "6B0E"                    # 0x16: bmi.s  draw_date        (0x26 - 0x18 = 0x0E)
        "3F07"                    # 0x18: loop: move.w d7,-(a7)
        "4EB9 00008CDC"           # 0x1A: jsr    $8CDC            (date + 1 day)
        "3E1F"                    # 0x20: move.w (a7)+,d7
        "51CF FFF4"               # 0x22: dbra   d7,loop
        "43F9 {row:08X}"          # 0x26: draw_date: lea row18,a1
        "41F9 {label:08X}"        # 0x2C: lea    label_great,a0
        "4EB9 00008166"           # 0x32: jsr    $8166            ('大勝')
        "5889"                    # 0x38: addq.l #4,a1
        "4EB9 00008BD8"           # 0x3A: jsr    $8BD8            (great-victory date)
        "6020"                    # 0x40: bra.s  restore          (0x62 - 0x42 = 0x20)
        "43F9 {row:08X}"          # 0x42: expired: lea row18,a1
        "41F9 {label:08X}"        # 0x48: lea    label_great,a0
        "4EB9 00008166"           # 0x4E: jsr    $8166            ('大勝')
        "5889"                    # 0x54: addq.l #4,a1
        "41F9 {expired:08X}"      # 0x56: lea    label_expired,a0
        "4EB9 00008166"           # 0x5C: jsr    $8166            ('已過期')
        "21EF 0004 CC14"          # 0x62: restore: move.l 4(a7),$CC14.w
        "33FC 8174 00C00004"      # 0x68: done: move.w #$8174,$C00004.l
        "4E75"                    # 0x70: rts
    )
    end_helper = bytes.fromhex(
        f"43F9 {tr.END_ROW_ORIG:08X}"  # lea $FF8910,a1 (row 18, standard mode)
        "4A38 CC38"                    # tst.b $CC38.w
        "6606"                         # bne.s +6 (rts)
        f"43F9 {tr.END_ROW_NEW:08X}"   # lea $FF8A90,a1 (row 21, campaign mode)
        "4E75"                         # rts
    )
    code_len = len(bytes.fromhex(vcode_tmpl.format(row=row18, label=0, expired=0)))
    assert code_len == 0x72, f"Unexpected VICTORY_CODE length: 0x{code_len:X}"
    helper_addr = tr.VICTORY + code_len
    label_addr = helper_addr + len(end_helper)
    st_great = {"file": "zh-tw", "addr": 0, "jp": "", "en": "大勝", "align": "right"}
    great_bytes = tr.string_bytes(st_great, cells_cnt, mid_font, small_font, ext)
    expired_addr = label_addr + len(great_bytes)
    expired_addr += expired_addr & 1
    st_exp = {"file": "zh-tw", "addr": 0, "jp": "", "en": "已過期", "align": "right"}
    exp_bytes = tr.string_bytes(st_exp, 8, mid_font, small_font, ext)
    assert expired_addr + len(exp_bytes) <= 0x101FE8, "VICTORY block overflow!"
    code = bytes.fromhex(vcode_tmpl.format(row=row18, label=label_addr, expired=expired_addr))
    rom[tr.END_ROW_SITE - 2:tr.END_ROW_SITE + 4] = bytes.fromhex(f"4EB9 {helper_addr:08X}")
    rom[tr.VICTORY:helper_addr] = code
    rom[helper_addr:label_addr] = end_helper
    rom[label_addr:label_addr + len(great_bytes)] = great_bytes
    rom[expired_addr:expired_addr + len(exp_bytes)] = exp_bytes


def write_pack(path, full_hd, cells_aa, shapes_aa, tok5, tok6, strips_aa):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    total = len(full_hd) + len(cells_aa) + len(shapes_aa) + len(tok5) + len(tok6) + len(strips_aa)
    with open(path, "wb") as f:
        f.write(b"GHDPACK1" + struct.pack("<I", total))
        for key32, tex1024 in full_hd.items():
            f.write(struct.pack("<BBH", 0, SCALE, 0) + key32 + tex1024)
        for key33, (tex1024, aux) in cells_aa.items():
            f.write(struct.pack("<BBH", 4, SCALE, aux) + key33 + tex1024)
        for key8, (tex1024, aux) in shapes_aa.items():
            f.write(struct.pack("<BBH", 3, SCALE, aux) + key8 + tex1024)
        for key8, aux in tok5:
            f.write(struct.pack("<BBH", 5, 0, aux) + key8)
        for key33, aux in tok6:
            f.write(struct.pack("<BBH", 6, 0, aux) + key33)
        for key8, tex1024 in strips_aa.items():
            f.write(struct.pack("<BBH", 7, SCALE, 0) + key8 + tex1024)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jp-rom", default=DEFAULT_JP_ROM)
    ap.add_argument("--out-rom", default=DEFAULT_OUT_ROM)
    ap.add_argument("--out-pack", default=DEFAULT_OUT_PACK)
    args = ap.parse_args()

    jp = open(args.jp_rom, "rb").read()
    if hashlib.sha256(jp).hexdigest() != tr.JP_SHA256:
        sys.exit(f"Not the JP Rev A ROM: {args.jp_rom}")

    chars = adtext.load_charmap()
    captions, tables, strings, briefs, graphics = tr.load_scripts(adtext.ROOT)

    zh_text = tomllib.load(open(ZH_TEXT_TOML, "rb"))
    zh_names = tomllib.load(open(ZH_NAMES_TOML, "rb"))
    zh_brief_data = tomllib.load(open(ZH_BRIEF_TOML, "rb"))
    zh_results_data = tomllib.load(open(ZH_RESULTS_TOML, "rb")) if os.path.exists(ZH_RESULTS_TOML) else {}
    zh_briefs_by_key = {
        (b["block"], b["offset"]): b["text"]
        for b in (zh_brief_data.get("briefing", []) + zh_results_data.get("briefing", []))
    }

    # Build Style-C 16x16 AA fonts
    fallback_16 = tr.brief_glyphs(jp)
    big_font   = AATextFont("big", fallback_16)
    mid_font   = AATextFont("mid", fallback_16)
    small_font = AATextFont("small", tr.small_glyphs())
    serif_font = AATextFont("serif_heavy", fallback_16)

    orig_set_text = tr.set_text
    orig_cells_of = tr.cells_of

    def wrapped_set_text(text, glyphs, space=tr.SPACE_WIDTH):
        if not isinstance(glyphs, AATextFont):
            return orig_set_text(text, glyphs, space)
        sp_w = glyphs.space
        out = []
        for ch in text:
            if ch == " ":
                out += [AACol(0, [ZERO_COL_64] * SCALE)] * sp_w
                continue
            aa = glyphs.aa_cols(ch)
            out += [AACol(c, aa[i * SCALE:(i + 1) * SCALE]) for i, c in enumerate(glyphs[ch])]
        return out

    def wrapped_cells_of(cols):
        cells = orig_cells_of(cols)
        for n, cell in enumerate(cells):
            c = list(cols[n * 16:n * 16 + 16]) + [0] * 16
            aa_64 = []
            for col in c[:16]:
                aa_64.extend(col.aa if isinstance(col, AACol) else [ZERO_COL_64] * SCALE)
            add_cell_aa(cell, aa_64, aux_base=0)
        return cells

    tr.set_text = wrapped_set_text
    tr.cells_of = wrapped_cells_of
    tr.wrap = cjk_wrap
    tr.brief_rows = lambda en, glyphs: style_c_brief_rows(en, mid_font, serif_font)

    # Prepare 16x16 strings + Turn Screen NOW/END -> 現在/期限!
    zh_strings_map = {int(k, 16): v for k, v in zh_text["strings"].items()}
    zh_strings = []
    for s in strings:
        ns = dict(s)
        a = s["addr"]
        val = zh_strings_map[a]
        if isinstance(val, list):
            ns["parts"] = val
            ns.pop("en", None)
        else:
            ns["en"] = val
            ns.pop("parts", None)
        ns.pop("font", None)
        ns.pop("group", None)
        if a in SERIF_STRING_ADDRS:
            ns["_tier"] = "serif"
        elif a in SMALL_STRING_ADDRS:
            ns["_tier"] = "small"
        elif a in MID_STRING_ADDRS or (0x0EF653 <= a <= 0x0EFB57):
            ns["_tier"] = "mid"
        if a in ALIGN_STRING_ADDRS:
            ns["align"] = ALIGN_STRING_ADDRS[a]
        zh_strings.append(ns)

    # Add Turn-screen 16x16 NOW ($0EF1EB) & END ($0EF1E7) -> right-aligned '現在' & '期限' in mid font!
    zh_strings.append({"file": "zh-tw", "addr": 0x0EF1EB, "jp": "ＮＯＷ", "en": "現在", "align": "right", "_tier": "mid"})
    zh_strings.append({"file": "zh-tw", "addr": 0x0EF1E7, "jp": "ＥＮＤ", "en": "期限", "align": "right", "_tier": "mid"})
    # System/Sound/Weather settings values ($0EF4F3..$0EF4FD, $0EF5AA..$0EF5AE) -> unified left-aligned Chinese at col 25!
    zh_strings.append({"file": "zh-tw", "addr": 0x0EF4F3, "jp": "ＲＥＡＬ", "en": "標準", "align": "left"})
    zh_strings.append({"file": "zh-tw", "addr": 0x0EF4F8, "jp": "ＡＵＴＯ", "en": "自動", "align": "left"})
    zh_strings.append({"file": "zh-tw", "addr": 0x0EF4FD, "jp": "ＦＡＳＴ", "en": "快速", "align": "left"})
    zh_strings.append({"file": "zh-tw", "addr": 0x0EF5AA, "jp": "ＯＮ\u3000", "en": "開啟", "align": "left"})
    zh_strings.append({"file": "zh-tw", "addr": 0x0EF5AE, "jp": "ＯＦＦ", "en": "關閉", "align": "left"})

    # Start patching 3 MiB ROM
    rom = bytearray(jp) + b"\xFF" * (tr.ROM_SIZE - len(jp))
    assert rom[tr.PATCH_SITE:tr.PATCH_SITE + 8] == tr.PATCH_ORIG
    rom[tr.PATCH_SITE:tr.PATCH_SITE + 8] = tr.PATCH_NEW
    rom[tr.ROUTINE:tr.ROUTINE + len(tr.ROUTINE_CODE)] = tr.ROUTINE_CODE
    assert rom[tr.REDIRECT_SITE:tr.REDIRECT_SITE + 8] == tr.REDIRECT_ORIG
    rom[tr.REDIRECT_SITE:tr.REDIRECT_SITE + 8] = tr.REDIRECT_NEW
    rom[tr.REDIRECT:tr.REDIRECT + len(tr.REDIRECT_CODE)] = tr.REDIRECT_CODE
    assert int.from_bytes(rom[tr.QUIT_TITLE_SITE:tr.QUIT_TITLE_SITE + 4], "big") == tr.QUIT_TITLE_ORIG
    rom[tr.QUIT_TITLE_SITE:tr.QUIT_TITLE_SITE + 4] = tr.QUIT_TITLE_NEW.to_bytes(4, "big")

    ext = {}
    pos = tr.STRINGS

    # 1. Intro Captions (Style C: SourceHanSerifTC-Heavy 900!)
    zh_caps = {int(k, 16): v for k, v in zh_text["captions"].items()}
    for cap in captions:
        site, addr = cap["site"], cap["addr"]
        assert rom[site:site + 2] == b"\x41\xF9" and int.from_bytes(rom[site + 2:site + 6], "big") == addr
        texts = zh_caps[site]
        src = addr
        data = bytearray()
        for line, text in zip(cap["lines"], texts):
            codes, src = adtext.read_codes(jp, src)
            assert adtext.decode(codes, chars) == line["jp"]
            cols = [0] * tr.TEXT_GAP + tr.set_text(text, serif_font)
            cells = tr.cells_of(cols)
            assert len(cells) <= tr.MAX_TEXT_CELLS, f"Caption too wide: {text}"
            out = bytearray(tr.FIXED_CODES[ch] for ch in line["fixed"])
            for cell in cells:
                n = ext.setdefault(cell, len(ext))
                out += bytes(tr.ESCAPE) + n.to_bytes(2, "big")
            data += bytes([len(line["fixed"]) + len(cells) - 1]) + out
        rom[pos:pos + len(data)] = data
        rom[site + 2:site + 6] = pos.to_bytes(4, "big")
        pos += len(data)

    # 2. All 335 + 2 (NOW/END) 16x16 UI / Menu / Unit Class / Error / Story strings
    orig_render = tr.render

    def style_c_render(s, count, big, small):
        tier = s.get("_tier")
        if tier == "serif":
            return orig_render(s, count, serif_font, small)
        if tier == "small":
            return orig_render(s, count, small_font, small)
        if tier == "mid":
            return orig_render(s, count, mid_font, small)
        return orig_render(s, count, big, small)

    tr.render = style_c_render
    tr.check_fit(jp, zh_strings, big_font, small_font)
    pos, table, text_stats = tr.apply_text(rom, jp, zh_strings, chars, big_font, small_font, ext, pos)
    print(f"16x16 UI strings: {text_stats}")

    # Strip registration helper:
    #   - Name tables (terrain, scenarios, armies, weapons, units) ALWAYS occupy stable IDs 0..1999
    #     (matching Rev 1 IDs so existing saves never shift!).
    #   - UI/Menu/Battle strips ALWAYS start at tid >= 2000.
    strips_aa = {}
    token_id_map = {}
    next_name_tid = 0
    next_ui_tid = 2000

    def register_strip(text, n_tiles=8, align="left", make_16x16=True, serif16=False, is_name=False, tall=False, align16="left"):
        nonlocal next_name_tid, next_ui_tid
        k = (is_name, text, n_tiles, align, make_16x16, serif16, tall, align16)
        if k in token_id_map:
            return token_id_map[k]
        if is_name:
            tid = next_name_tid
            next_name_tid += 1
            assert tid < 2000
        else:
            tid = next_ui_tid
            next_ui_tid += 1
            assert tid < 4096
        token_id_map[k] = tid
        if tall:
            t8, b8 = render_tall_strip_8x8(text, n_tiles=n_tiles, align=align)
            for idx, tex in enumerate(t8):
                strips_aa[struct.pack("<BBHBB2x", ord("S"), 4, tid, idx, 0)] = tex
            for idx, tex in enumerate(b8):
                strips_aa[struct.pack("<BBHBB2x", ord("S"), 5, tid, idx, 0)] = tex
        else:
            s8 = render_strip_8x8(text, n_tiles=n_tiles, align=align)
            for idx, tex in enumerate(s8):
                skey = struct.pack("<BBHBB2x", ord("S"), 0, tid, idx, 0)
                strips_aa[skey] = tex
        if make_16x16:
            t16, b16 = render_strip_16x16(text, use_serif=serif16, align=align16)
            for idx, tex in enumerate(t16):
                skey = struct.pack("<BBHBB2x", ord("S"), 1, tid, idx, 0)
                strips_aa[skey] = tex
            for idx, tex in enumerate(b16):
                skey = struct.pack("<BBHBB2x", ord("S"), 2, tid, idx, 0)
                strips_aa[skey] = tex
        return tid

    short_id_map = {}
    next_short_id = 0

    def register_short_strip(text, n_tiles=3, align="center"):
        nonlocal next_short_id
        k = (text, n_tiles, align)
        if k in short_id_map:
            return short_id_map[k]
        sid = next_short_id
        next_short_id += 1
        assert sid < 64
        short_id_map[k] = sid
        s8 = render_strip_8x8(text, n_tiles=n_tiles, align=align)
        for idx, tex in enumerate(s8):
            skey = struct.pack("<BBHBB2x", ord("S"), 3, sid, idx, 0)
            strips_aa[skey] = tex
        return sid

    # Dedicated mid-size right-aligned '天候：' for Turn Screen & Status Screen ($010F30 lea $000EF43A,a0)
    # so $0EF43A stays centered BIG '天候' in the System Settings menu!
    assert rom[0x10F2E:0x10F34] == bytes.fromhex("41F9000EF43A"), "Unexpected lea at $010F30"
    pos += pos & 1
    weather_lbl_addr = pos
    w_st = {"file": "zh-tw", "addr": 0, "jp": "", "en": "天候：", "align": "right"}
    w_data = tr.string_bytes(w_st, 4, mid_font, small_font, ext)
    rom[pos:pos + len(w_data)] = w_data
    pos += len(w_data)
    rom[0x10F30:0x10F34] = weather_lbl_addr.to_bytes(4, "big")

    # Dedicated mid-size right-aligned '開戰' for Scenario Card ($00222A: lea $0EF47E,a0 / lea $FF8990,a1)
    # moved to col 10 ($FF8994, 2 cells) so 劇本 / 氣候 / 開戰 all end at col 13!
    # ($0EF47E stays BIG centered '開戰' for the Standard Mode menu!)
    assert rom[0x00222A:0x002236] == bytes.fromhex("41F9000EF47E43F900FF8990"), "Unexpected Scenario Card 開戰 code"
    pos += pos & 1
    scen_start_addr = pos
    ss_st = {"file": "zh-tw", "addr": 0, "jp": "", "en": "開戰", "align": "right"}
    ss_data = tr.string_bytes(ss_st, 2, mid_font, small_font, ext)
    rom[pos:pos + len(ss_data)] = ss_data
    pos += len(ss_data)
    rom[0x00222C:0x002230] = scen_start_addr.to_bytes(4, "big")
    rom[0x002232:0x002236] = (0x00FF8994).to_bytes(4, "big")

    # Status Overview '作戰目標' ($010CD4..$010CE8): center at col 5 ($FF830A) and NOP 1-tile gap ($010CE6)
    assert rom[0x010CD4:0x010CE8] == bytes.fromhex("43F900FF830841F9000EF5B94EB9000081665489"), "Unexpected 作戰目標 code"
    rom[0x010CD6:0x010CDA] = (0x00FF830A).to_bytes(4, "big")
    rom[0x010CE6:0x010CE8] = bytes.fromhex("4E71")

    # Attack Target Popup ($00D550/$00D582) & Second Popup ($00E954/$00E986):
    # - Move '部隊' 2 tiles left ($FFE236 -> $FFE232, col 1 flush with 騎兵) using a 6-tile left-aligned strip
    #   so a1 still finishes at col 7 before X/Y/戰力/數量!
    # - Replace 1-tile 'N' ($0EF1BC) with 2-tile left-aligned '數量'!
    assert rom[0x00D550:0x00D55A] == bytes.fromhex("41F9000EF1AF43F8E236"), "Unexpected Attack Popup NAME"
    assert rom[0x00D582:0x00D588] == bytes.fromhex("41F9000EF1BC"), "Unexpected Attack Popup N"
    assert rom[0x00E954:0x00E95E] == bytes.fromhex("41F9000EF1AF43F8E236"), "Unexpected Second Popup NAME"
    assert rom[0x00E986:0x00E98C] == bytes.fromhex("41F9000EF1BC"), "Unexpected Second Popup N"
    pos += pos & 1
    popup_unit_addr = pos
    tid_pu = register_strip("部隊", n_tiles=6, align="left", make_16x16=False)
    rom[pos] = 6 - 1
    rom[pos + 1:pos + 1 + 6] = encode_token(tid_pu, 6)
    pos += 1 + 6
    pos += pos & 1
    popup_qty_addr = pos
    sid_pq = register_short_strip("數量", n_tiles=2, align="left")
    rom[pos] = 2 - 1
    rom[pos + 1:pos + 1 + 2] = encode_short_token(sid_pq, 2)
    pos += 1 + 2
    rom[0x00D552:0x00D556] = popup_unit_addr.to_bytes(4, "big")
    rom[0x00D558:0x00D55A] = bytes.fromhex("E232")
    rom[0x00D584:0x00D588] = popup_qty_addr.to_bytes(4, "big")
    rom[0x00E956:0x00E95A] = popup_unit_addr.to_bytes(4, "big")
    rom[0x00E95C:0x00E95E] = bytes.fromhex("E232")
    rom[0x00E988:0x00E98C] = popup_qty_addr.to_bytes(4, "big")

    # Map HUD bottom bar alignment:
    # - Left side: align '經驗' ($009B78/$009BAA) flush-left under unit name (col 3 -> col 2),
    #   and shift EXP bar ($009B68) 1 tile left (col 6 -> col 5) to stay tight next to '經驗'!
    # - Right side: shift terrain name ($009C50, e.g. '森林') 1 tile right (col 21 -> col 22)
    #   so BOTH terrain name and '耐久' align vertically with 1-tile breathing space after terrain icon!
    assert rom[0x009B68:0x009B6E] == bytes.fromhex("43F900FF8E0C"), "Unexpected HUD EXP bar addr"
    assert rom[0x009B78:0x009B7E] == bytes.fromhex("43F900FF8E06"), "Unexpected HUD EXP label draw"
    assert rom[0x009BAA:0x009BB0] == bytes.fromhex("43F900FF8E06"), "Unexpected HUD EXP label clear"
    assert rom[0x009C50:0x009C56] == bytes.fromhex("43F900FF8DAA"), "Unexpected HUD terrain name addr"
    rom[0x009B6A:0x009B6E] = (0x00FF8E0A).to_bytes(4, "big")
    rom[0x009B7A:0x009B7E] = (0x00FF8E04).to_bytes(4, "big")
    rom[0x009BAC:0x009BB0] = (0x00FF8E04).to_bytes(4, "big")
    rom[0x009C52:0x009C56] = (0x00FF8DAC).to_bytes(4, "big")

    # 3. Port Extra strings ($101FF0: HD全圖, $101FF4: 戰役開戰年份：1939..1946 + 離開遊戲)
    port_zh = zh_text.get("port", {})
    found = tr.all_strings(jp)
    settings_count = len(found[0x0EF4BD][0])
    pos += pos & 1
    rom[tr.EXTRA_POINTERS:tr.EXTRA_POINTERS + 4] = pos.to_bytes(4, "big")
    hd_lbl = {"file": "zh-tw", "addr": 0, "jp": "", "en": port_zh.get("HD map", "HD全圖")}
    hd_data = tr.string_bytes(hd_lbl, settings_count, big_font, small_font, ext)
    rom[pos:pos + len(hd_data)] = hd_data
    pos += 1 + 4 * settings_count

    rom[tr.EXTRA_POINTERS + 4:tr.EXTRA_POINTERS + 8] = pos.to_bytes(4, "big")
    start_len = 19  # matches "CAMPAIGN START 1939" stride (all 8 rows identical length!)
    for year in tr.START_YEARS:
        tid = register_strip(f"戰役開戰年份：{year}", n_tiles=start_len, align="left", make_16x16=False, tall=True)
        rom[pos] = start_len - 1
        rom[pos + 1:pos + 1 + start_len] = encode_token(tid, start_len)
        pos += 1 + start_len
    quit_len = 9
    qtid = register_strip("離開遊戲", n_tiles=quit_len, align="left", make_16x16=False, tall=True)
    rom[pos] = quit_len - 1
    rom[pos + 1:pos + 1 + quit_len] = encode_token(qtid, quit_len)
    pos += 1 + quit_len

    # Main Menu '遊戲設定' submenu tall strings table ($101FE8 -> 12 uint32 pointers, all 19-tile tall!)
    pos += pos & 1
    mm_opt_labels = [
        "遊戲設定",
        "返回主選單",
        "敵軍思考加速：開啟",
        "敵軍思考加速：關閉",
        "敵軍戰鬥加速：1×",
        "敵軍戰鬥加速：2×",
        "敵軍戰鬥加速：4×",
        "敵軍戰鬥加速：極速",
        "預設地圖視角：標準近景",
        "預設地圖視角：廣角全圖",
        "操作方式：手把預設",
        "操作方式：鍵盤預設",
    ]
    rom[0x101FE8:0x101FEC] = pos.to_bytes(4, "big")
    mm_tbl, pos = pos, pos + 4 * len(mm_opt_labels)
    for i, lbl in enumerate(mm_opt_labels):
        rom[mm_tbl + 4 * i:mm_tbl + 4 * i + 4] = pos.to_bytes(4, "big")
        mtid = register_strip(lbl, n_tiles=start_len, align="left", make_16x16=False, tall=True)
        rom[pos] = start_len - 1
        rom[pos + 1:pos + 1 + start_len] = encode_token(mtid, start_len)
        pos += 1 + start_len

    # 4. Port Restart ($101FFC) & Speed ($101FEC)
    pos += pos & 1
    rom[tr.RESTART_POINTER:tr.RESTART_POINTER + 4] = pos.to_bytes(4, "big")
    restart_txt = port_zh.get("Restart", "重來")
    for _eng, like in tr.RESTART_STRINGS:
        rcount = len(found[like][0])
        st = {"file": "zh-tw", "addr": 0, "jp": "", "en": restart_txt, "align": "center"}
        rdata = tr.string_bytes(st, rcount, big_font, small_font, ext)
        rom[pos:pos + len(rdata)] = rdata
        pos += 1 + 4 * rcount

    pos += pos & 1
    rom[tr.SPEED_POINTER:tr.SPEED_POINTER + 4] = pos.to_bytes(4, "big")
    s_table, pos = pos, pos + 4 * (len(tr.SPEED_LABELS) + len(tr.SPEED_VALUES))
    for i, eng_lbl in enumerate(tr.SPEED_LABELS):
        rom[s_table + 4 * i:s_table + 4 * i + 4] = pos.to_bytes(4, "big")
        st = {"file": "zh-tw", "addr": 0, "jp": "", "en": port_zh.get(eng_lbl, eng_lbl)}
        sdata = tr.string_bytes(st, settings_count, big_font, small_font, ext)
        rom[pos:pos + len(sdata)] = sdata
        pos += 1 + 4 * settings_count
    zh_speed_vals = ["１×", "２×", "４×", "極速"]
    for i, val in enumerate(zh_speed_vals, len(tr.SPEED_LABELS)):
        rom[s_table + 4 * i:s_table + 4 * i + 4] = pos.to_bytes(4, "big")
        st = {"file": "zh-tw", "addr": 0, "jp": "", "en": val, "align": "left"}
        sdata = tr.string_bytes(st, tr.LANGUAGE_VALUE_CELLS, big_font, small_font, ext)
        rom[pos:pos + len(sdata)] = sdata
        pos += len(sdata)

    # 5. Briefings (missions 1-5 zh-TW with Style-C Serif Heavy titles + mid Bold body!)
    zh_brief_entries = []
    for b in briefs:
        nb = dict(b)
        key = (b["block"], b["offset"])
        nb["en"] = zh_briefs_by_key.get(key, [])
        zh_brief_entries.append(nb)
    dummy_lang = []
    pos, brief_stats, _ = tr.apply_briefings(rom, jp, zh_brief_entries, chars, mid_font, ext, pos, dummy_lang)
    print("Briefings:", ", ".join(brief_stats))

    # 6. Intro Graphic: keep original JP 'credits' (資料提供); re-letter 'subtitle' -> 德意志電擊作戰
    full_hd = {}
    zh_gfx = zh_text.get("graphics", {})
    for g in graphics:
        if g["name"] == "credits":
            continue
        site, addr = g["site"], g["addr"]
        assert rom[site - 2:site] == b"\x41\xF9" and int.from_bytes(rom[site:site + 4], "big") == addr
        text = zh_gfx.get(g["name"], g["en"])
        packed, _end, g_hd = build_graphic_hd_full(jp, g, text, serif_font)
        full_hd.update(g_hd)
        pos += pos & 1
        rom[pos:pos + len(packed)] = packed
        rom[site:site + 4] = pos.to_bytes(4, "big")
        pos += len(packed)
        print(f"Graphic {g['name']}: '{text}' ({len(packed)} B packed, {len(g_hd)} 4x HD kind-0 tiles)")

    # 7. Tokenize ALL 5 Name Tables (stable IDs 0..996) + Main Menu + UI 4-byte + UI 2-3 byte + Battle!
    specs = {t[0]: t for t in adtext.TEXT_TABLES}
    for sec in ("terrain", "scenarios", "armies", "weapons", "units"):
        _, start, count, stride, fmt = specs[sec]
        offset = 1 if fmt == "len" else 0
        sec_map = zh_names[sec]
        serif16 = (sec == "scenarios")
        align16 = "center" if sec == "armies" else "left"
        done = 0
        for k in range(count):
            a = start + k * stride + offset
            raw = adtext.decode(list(jp[a:a + 8]), chars).rstrip("\u3000")
            if not raw:
                continue
            zh = sec_map[raw]
            tid = register_strip(zh, n_tiles=8, align="left", make_16x16=True, serif16=serif16, is_name=True, align16=align16)
            rom[a:a + 8] = encode_token(tid, 8)
            done += 1
        print(f"Tokenized {sec:10s}: {done}/{count} records")

    for maddr, mlen, mzh, malign in MAIN_MENU_8X8:
        assert rom[maddr] == mlen - 1, f"Main menu len mismatch at ${maddr:06X}: {rom[maddr]}"
        tid = register_strip(mzh, n_tiles=mlen, align=malign, make_16x16=False, tall=True)
        rom[maddr + 1:maddr + 1 + mlen] = encode_token(tid, mlen)
    for uaddr, ulen, uzh, ualign in UI_4BYTE_8X8:
        assert rom[uaddr] == ulen - 1, f"UI 4B len mismatch at ${uaddr:06X}: {rom[uaddr]}"
        tid = register_strip(uzh, n_tiles=ulen, align=ualign, make_16x16=False)
        rom[uaddr + 1:uaddr + 1 + ulen] = encode_token(tid, ulen)
    # Status Overview table header ($0EF5D6, 11 tiles at col 2..12): exact tile alignment over 37 / 32 / 首都 Y1!
    assert rom[0x0EF5D6] == 11 - 1, f"Unexpected len at $0EF5D6: {rom[0x0EF5D6]}"
    tid_st_hdr = next_ui_tid
    next_ui_tid += 1
    st_hdr_slices = render_column_strip_8x8(
        [(0, 2, "center", "X"), (2, 2, "center", "Y"), (5, 6, "left", "目標")],
        n_tiles=11,
    )
    for idx, tex in enumerate(st_hdr_slices):
        strips_aa[struct.pack("<BBHBB2x", ord("S"), 0, tid_st_hdr, idx, 0)] = tex
    rom[0x0EF5D7:0x0EF5D7 + 11] = encode_token(tid_st_hdr, 11)
    for saddr, slen, szh, salign in UI_SHORT_8X8:
        assert rom[saddr] == slen - 1, f"UI short len mismatch at ${saddr:06X}: {rom[saddr]}"
        sid = register_short_strip(szh, n_tiles=slen, align=salign)
        rom[saddr + 1:saddr + 1 + slen] = encode_short_token(sid, slen)
    print(f"Tokenized UI labels : {len(MAIN_MENU_8X8)} main + {len(UI_4BYTE_8X8)} 4B + {len(UI_SHORT_8X8)} short")

    for baddr, blen, bzh in BATTLE_8X8_LABELS:
        assert rom[baddr] == blen - 1, f"Unexpected len at ${baddr:06X}: {rom[baddr]}"
        tid = register_strip(bzh, n_tiles=blen, align="center", make_16x16=False)
        rom[baddr + 1:baddr + 1 + blen] = encode_token(tid, blen)
    for maddr, mlen, mzh in MUSIC_8X8_LABELS:
        assert rom[maddr] == mlen - 1, f"Unexpected music len at ${maddr:06X}: {rom[maddr]}"
        tid = register_strip(mzh, n_tiles=mlen, align="left", make_16x16=False)
        rom[maddr + 1:maddr + 1 + mlen] = encode_token(tid, mlen)
    print(f"Tokenized battle+bgm: {len(BATTLE_8X8_LABELS)}+{len(MUSIC_8X8_LABELS)} (name_ids={next_name_tid}, ui_ids={next_ui_tid - 2000}, short_ids={next_short_id})")

    # Optional: INITIATIVE -> 先制攻擊 4x HD kind-0 tiles (if json exists)
    if os.path.exists(INITIATIVE_JSON):
        init_info = json.load(open(INITIATIVE_JSON, "r", encoding="utf-8"))
        tile_keys = [bytes.fromhex(h) for h in init_info["tiles"]]
        n_t = len(tile_keys)
        W4, H4 = n_t * 32, 32
        font_init = get_font(FONT_SERIF_HVY, 26)
        im_init = Image.new("L", (W4, H4), 0)
        dr = ImageDraw.Draw(im_init)
        lbl = "先制攻擊"
        bbox = dr.textbbox((0, 0), lbl, font=font_init)
        tw = font_init.getlength(lbl)
        th = bbox[3] - bbox[1]
        dr.text((round((W4 - tw) / 2), round((H4 - th) / 2) - bbox[1]), lbl, fill=255, font=font_init)
        m_init = im_init.tobytes()
        bg_i = init_info["bg_nib"]
        fg_i = init_info["fg_nib"]
        sh_i = init_info.get("shadow_nib", bg_i)
        canvas = bytearray([bg_i] * (W4 * H4))
        if sh_i != bg_i:
            for y in range(H4 - 2):
                for x in range(W4 - 2):
                    if m_init[y * W4 + x] >= 100:
                        canvas[(y + 2) * W4 + (x + 2)] = sh_i
        for i, v in enumerate(m_init):
            if v >= 115:
                canvas[i] = fg_i
        for k, key32 in enumerate(tile_keys):
            buf = bytearray(32 * 32)
            for y in range(32):
                buf[y * 32:(y + 1) * 32] = canvas[y * W4 + k * 32:y * W4 + (k + 1) * 32]
            full_hd[key32] = bytes(buf)
        print(f"Added INITIATIVE -> 先制攻擊 ({n_t} 4x HD kind-0 tiles)")

    # 8. Finalize ROM pointers, redirect table, victory date ('大勝'), extended glyphs, checksum
    assert pos <= tr.TEXT_END, f"Text area overflow: ${pos:06X}"
    rom[tr.ROUTINE + tr.EXT_BASE_OPERAND:tr.ROUTINE + tr.EXT_BASE_OPERAND + 4] = tr.EXT_GLYPHS.to_bytes(4, "big")
    assert tr.TABLE + 8 * len(table) + 4 <= tr.VICTORY
    apply_victory_date_zhtw(rom, mid_font, small_font, ext)
    for i, (a, b) in enumerate(table):
        rom[tr.TABLE + 8 * i:tr.TABLE + 8 * i + 8] = a.to_bytes(4, "big") + b.to_bytes(4, "big")
    rom[tr.TABLE + 8 * len(table):tr.TABLE + 8 * len(table) + 4] = bytes(4)
    assert tr.EXT_GLYPHS + len(ext) * 32 <= tr.ROM_SIZE
    for cell, n in ext.items():
        rom[tr.EXT_GLYPHS + n * 32:tr.EXT_GLYPHS + n * 32 + 32] = cell

    rom[0x1A4:0x1A8] = (tr.ROM_SIZE - 1).to_bytes(4, "big")
    checksum = sum(int.from_bytes(rom[i:i + 2], "big") for i in range(0x200, tr.ROM_SIZE, 2)) & 0xFFFF
    rom[0x18E:0x190] = checksum.to_bytes(2, "big")

    os.makedirs(os.path.dirname(os.path.abspath(args.out_rom)), exist_ok=True)
    with open(args.out_rom, "wb") as f:
        f.write(rom)

    # 9. Assemble HD Pack (kind 0, 3, 4, 5, 6, 7 with reflow aux metadata)
    collect_fixed_16x16(jp)
    cells_out = {}  # key33 -> (tex1024, aux)
    conflicts = 0
    for cell, bucket in CELLS_AA.items():
        q4, (_cnt, aux_base) = max(bucket.items(), key=lambda kv: kv[1][0])
        if len(bucket) > 1:
            conflicts += 1
        inv = bytes(255 - b for b in cell)
        aux_norm = aux_base
        aux_inv  = (aux_base | 0x4000) if (aux_base & 0x8000) else 0
        for q in range(4):
            cells_out[cell + bytes([q])] = (q4[q], aux_norm)
            cells_out.setdefault(inv + bytes([q]), (bytes(255 - v for v in q4[q]), aux_inv))

    shapes_out = collect_8x8_aa(jp)
    tok5, tok6 = collect_token_symbols(jp)
    write_pack(args.out_pack, full_hd, cells_out, shapes_out, tok5, tok6, strips_aa)

    crc = zlib.crc32(rom) & 0xFFFFFFFF
    pack_mb = os.path.getsize(args.out_pack) / (1024 * 1024)
    print(f"\n=== ZH-TW REV 10 BUILD DONE ===")
    print(f"ROM:  {args.out_rom} ({len(rom):,} B, CRC32=0x{crc:08X}, ext_glyphs={len(ext)})")
    print(f"PACK: {args.out_pack} ({pack_mb:.1f} MB) — kind0={len(full_hd)}, kind4={len(cells_out)} "
          f"({len(CELLS_AA)} cells, {conflicts} conflicts), kind3={len(shapes_out)}, "
          f"kind5={len(tok5)}, kind6={len(tok6)}, kind7={len(strips_aa)}")


if __name__ == "__main__":
    main()
