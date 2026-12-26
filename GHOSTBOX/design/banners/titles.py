"""Outlines of the banner titles: Roboto Flex at full weight, the width axis fitted so that long words fill the line."""
import json, sys
import uharfbuzz as hb
from fontTools.ttLib import TTFont
from fontTools.pens.svgPathPen import SVGPathPen
from io import BytesIO

TITLES = {
    "main": ("GHOSTBOX", "GHOSTBOX"), "functions": ("ФУНКЦИИ", "FEATURES"), "automation": ("АВТОМАТИЗАЦИЯ", "AUTOMATION"),
    "ai": ("ИИ", "AI"), "humor": ("ЮМОР", "HUMOR"), "messages": ("СООБЩЕНИЯ", "MESSAGES"), "tools": ("ИНСТРУМЕНТЫ", "TOOLS"),
    "settings": ("НАСТРОЙКИ", "SETTINGS"), "business": ("ПОДКЛЮЧЕНИЕ", "CONNECTION"), "ai_settings": ("НАСТРОЙКИ ИИ", "AI SETTINGS"),
    "help": ("ПОМОЩЬ", "HELP"), "profile": ("ПРОФИЛЬ", "PROFILE"), "privacy": ("ПРИВАТНОСТЬ", "PRIVACY"), "archive": ("АРХИВ", "ARCHIVE"),
    "tasks": ("ЗАДАЧИ", "TASKS"), "pro": ("PRO", "PRO"), "admin": ("АДМИНКА", "ADMIN"), "donate": ("ДОНАТ", "DONATE"),
    "subscribe": ("КАНАЛ", "CHANNEL"), "voice": ("ГОЛОС", "VOICE"), "secret": ("ИНКОГНИТО", "INCOGNITO"),
    "fonts": ("ШРИФТЫ", "FONTS"),
}
CAP, WIDTH = 150.0, 1188.0          # px of a 1280 x 640 frame
def face(name):
    f = TTFont(f"node_modules/@fontsource-variable/roboto-flex/files/roboto-flex-{name}-full-normal.woff2"); f.flavor = None
    b = BytesIO(); f.save(b); return f, hb.Font(hb.Face(b.getvalue()))
FACES = {n: face(n) for n in ("cyrillic", "latin")}
UPEM = FACES["latin"][0]["head"].unitsPerEm
CAPH = 1456 / 2048 if UPEM == 2048 else 0.711

def weight(wdth):
    """narrow letters need open counters, so they are a little lighter"""
    return 560 + (930 - 560) * min(1, max(0, (wdth - 25) / 85))

def shape(text, wdth):
    """[(path, x, advance)] in em units"""
    wght = weight(wdth)
    name = "cyrillic" if any("А" <= c <= "я" for c in text) else "latin"
    _, font = FACES[name]
    font.set_variations({"wght": wght, "wdth": wdth, "opsz": 144})
    out, x = [], 0.0
    for word in text.split(" "):
        if out: x += 0.24 * UPEM * (0.5 + wdth / 200)
        buf = hb.Buffer(); buf.add_str(word); buf.guess_segment_properties(); hb.shape(font, buf, {"kern": True})
        for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
            pen = SVGPathPen(None); font.draw_glyph_with_pen(info.codepoint, pen)
            out.append((pen.getCommands(), x + pos.x_offset, pos.x_advance)); x += pos.x_advance
    return out, x

def fit(text):
    size = CAP / CAPH
    track = 0.004 * size
    lo, hi = 25.0, 151.0
    width = lambda w: shape(text, w)[1] / UPEM * size + track * (len(text) - 1)
    if width(hi) <= WIDTH: w = hi
    else:
        for _ in range(30):
            mid = (lo + hi) / 2
            if width(mid) > WIDTH: hi = mid
            else: lo = mid
        w = lo
    glyphs, total = shape(text, w)
    k = size / UPEM
    return {"text": text, "wdth": round(w, 1), "k": k, "width": round(total * k + track * (len(text) - 1), 1),
            "glyphs": [{"d": d, "x": round(x * k + i * track, 2), "w": round(a * k, 2)} for i, (d, x, a) in enumerate(glyphs)]}

out = {key: {"ru": fit(ru), "en": fit(en)} for key, (ru, en) in TITLES.items()}
json.dump(out, open("src/titles.json", "w"), ensure_ascii=False)
for k, v in out.items(): print(f"{k:12} {v['ru']['text']:14} wdth {v['ru']['wdth']:6} w {v['ru']['width']:7} | {v['en']['text']:12} wdth {v['en']['wdth']:6} w {v['en']['width']}")
g = FACES["cyrillic"][0]; print("upem", UPEM, "cap", g["OS/2"].sCapHeight if hasattr(g["OS/2"], "sCapHeight") else None, [ (a.axisTag, a.minValue, a.maxValue) for a in g["fvar"].axes][:6])
