"""Backgrounds, thumbnails and caption files."""
import hashlib
import json
import os
import random
import re
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONT_KN = str(ROOT / "assets/fonts/NotoSansKannada-Bold.ttf")
FONT_LATIN = str(ROOT / "assets/fonts/NotoSans-Bold.ttf")
FONTS_DIR = str(ROOT / "assets/fonts")

BG = (11, 16, 26)
GREEN = (38, 166, 91)
RED = (231, 76, 60)
ACCENT = (255, 196, 0)

KANNADA = re.compile(r"[ಀ-೿‌‍]")


# ---------------------------------------------------------------- chart backgrounds
def candle_chart(w: int, h: int, seed: int, trend: float = 0.0) -> Image.Image:
    rnd = random.Random(seed)
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    for gx in range(0, w, w // 12):
        d.line([(gx, 0), (gx, h)], fill=(22, 30, 44), width=1)
    for gy in range(0, h, h // 10):
        d.line([(0, gy), (w, gy)], fill=(22, 30, 44), width=1)
    n = 70
    price, ohlc = 100.0, []
    for _ in range(n):
        o = price
        c = o + rnd.gauss(trend, 1.6)
        hi = max(o, c) + abs(rnd.gauss(0, 0.9))
        lo = min(o, c) - abs(rnd.gauss(0, 0.9))
        ohlc.append((o, hi, lo, c))
        price = c
    lo_all = min(x[2] for x in ohlc)
    hi_all = max(x[1] for x in ohlc)
    top, bot = h * 0.12, h * 0.88

    def y(p):
        return bot - (p - lo_all) / (hi_all - lo_all + 1e-9) * (bot - top)

    step = w / n
    closes = []
    for i, (o, hi, lo, c) in enumerate(ohlc):
        x = step * (i + 0.5)
        col = GREEN if c >= o else RED
        d.line([(x, y(hi)), (x, y(lo))], fill=col, width=max(2, w // 600))
        bw = step * 0.32
        y0, y1 = sorted([y(o), y(c)])
        d.rectangle([x - bw, y0, x + bw, max(y1, y0 + 2)], fill=col)
        closes.append((x, y(c)))
    # 10-period moving average
    ma = []
    for i in range(9, n):
        ma.append((closes[i][0], sum(p[1] for p in closes[i - 9:i + 1]) / 10))
    d.line(ma, fill=(80, 140, 255), width=max(3, w // 500))
    img = img.filter(ImageFilter.GaussianBlur(1.2))
    # darken so captions stay readable
    return Image.blend(img, Image.new("RGB", (w, h), (0, 0, 0)), 0.22)


# ---------------------------------------------------------------- stock footage
def pexels_clip(query: str, portrait: bool, cache: Path):
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return None
    cache.mkdir(parents=True, exist_ok=True)
    tag = hashlib.md5(f"{query}{portrait}".encode()).hexdigest()[:10]
    out = cache / f"{tag}.mp4"
    if out.exists():
        return out
    for q in (query, "stock market chart", "trading screen"):
        try:
            r = requests.get("https://api.pexels.com/videos/search", headers={"Authorization": key},
                             params={"query": q, "per_page": 8,
                                     "orientation": "portrait" if portrait else "landscape"},
                             timeout=30)
            r.raise_for_status()
            vids = r.json().get("videos", [])
        except Exception as e:  # stock footage is optional, never fail the video for it
            print("  pexels:", e)
            return None
        rnd = random.Random(tag)
        rnd.shuffle(vids)
        for v in vids:
            files = [f for f in v["video_files"] if f.get("height") and 700 <= max(f["width"], f["height"]) <= 2000]
            if not files:
                continue
            f = max(files, key=lambda f: f["height"])
            data = requests.get(f["link"], timeout=120).content
            out.write_bytes(data)
            return out
    return None


# ---------------------------------------------------------------- text helpers
def _runs(text: str):
    """Split text into (is_kannada, chunk) runs so each gets a font that has its glyphs."""
    runs, cur, cur_k = [], "", None
    for ch in text:
        k = bool(KANNADA.match(ch)) if not ch.isspace() and ch not in "?!.,:" else cur_k
        if cur_k is None or k == cur_k:
            cur += ch
            cur_k = k if cur_k is None else cur_k
        else:
            runs.append((cur_k, cur))
            cur, cur_k = ch, k
    if cur:
        runs.append((bool(cur_k), cur))
    return runs


def draw_mixed(d: ImageDraw.ImageDraw, xy, text, size, fill, stroke=0, measure=False):
    fk = ImageFont.truetype(FONT_KN, size, layout_engine=ImageFont.Layout.RAQM)
    fl = ImageFont.truetype(FONT_LATIN, size, layout_engine=ImageFont.Layout.RAQM)
    x, y = xy
    for is_k, chunk in _runs(text):
        f = fk if is_k else fl
        w = d.textlength(chunk, font=f)
        if not measure:
            d.text((x, y), chunk, font=f, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))
        x += w
    return x - xy[0]


def wrap_mixed(d, text, size, max_w):
    words, lines, cur = text.split(), [], ""
    for wd in words:
        trial = (cur + " " + wd).strip()
        if draw_mixed(d, (0, 0), trial, size, None, measure=True) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = wd
    if cur:
        lines.append(cur)
    return lines


def thumbnail(text: str, day: int, out: Path, seed: int):
    W, H = 1280, 720
    img = candle_chart(W, H, seed, trend=0.35)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 22, H], fill=ACCENT)
    # Day badge
    badge = f"DAY {day}/100"
    bw = draw_mixed(d, (0, 0), badge, 52, None, measure=True)
    d.rounded_rectangle([60, 48, 60 + bw + 48, 128], 18, fill=ACCENT)
    draw_mixed(d, (84, 52), badge, 52, (10, 10, 10))
    parts = [p.strip() for p in re.split(r"[·|]", text) if p.strip()]
    main, sub = parts[0], " · ".join(parts[1:])
    size = 118
    while size > 60:
        lines = wrap_mixed(d, main, size, W - 140)
        if len(lines) <= 2:
            break
        size -= 8
    y = 190 if sub else 230
    for ln in lines:
        draw_mixed(d, (64, y), ln, size, (255, 255, 255), stroke=6)
        y += int(size * 1.45)
    if sub:
        draw_mixed(d, (64, y + 10), sub, 64, ACCENT, stroke=4)
    draw_mixed(d, (64, H - 80), "ಕನ್ನಡದಲ್ಲಿ ಟ್ರೇಡಿಂಗ್ ರಿವಿಷನ್", 40, (200, 210, 225))
    img.save(out, quality=90)
    return out


# ---------------------------------------------------------------- captions
def _chunks(sentence: str, max_chars: int):
    words, out, cur = sentence.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > max_chars:
            out.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        out.append(cur)
    return out


def caption_cues(cues, short: bool):
    max_chars = 26 if short else 48
    out = []
    for start, end, sent in cues:
        parts = _chunks(sent, max_chars)
        total = sum(len(p) for p in parts) or 1
        t = start
        for p in parts:
            dur = (end - start) * len(p) / total
            out.append((t, t + dur, p))
            t += dur
    return out


def _ts_srt(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def _ts_ass(t):
    cs = int(round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def write_srt(cues, path: Path):
    lines = []
    for i, (s, e, txt) in enumerate(cues, 1):
        lines += [str(i), f"{_ts_srt(s)} --> {_ts_srt(e)}", txt, ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def write_ass(cues, headings, path: Path, W: int, H: int, short: bool, day: int):
    cap_size = 92 if short else 60
    head_size = 88 if short else 64
    cap_margin = int(H * 0.22) if short else 70
    ass = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Noto Sans Kannada,{cap_size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,-1,0,0,0,100,100,0,0,1,5,2,2,60,60,{cap_margin},1
Style: Head,Noto Sans Kannada,{head_size},&H0000C4FF,&H0000C4FF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,6,0,8,60,60,{int(H * 0.16) if short else 80},1
Style: Badge,Noto Sans,{int(head_size * 0.6)},&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,2,0,1,3,0,7,40,40,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    total = max(e for _, e, _ in cues) + 1
    ev = [f"Dialogue: 0,{_ts_ass(0)},{_ts_ass(total)},Badge,,0,0,0,,DAY {day}/100"]
    for s, e, txt in headings:
        ev.append(f"Dialogue: 1,{_ts_ass(s)},{_ts_ass(e)},Head,,0,0,0,,{{\\fad(250,250)}}{txt}")
    for s, e, txt in cues:
        ev.append(f"Dialogue: 2,{_ts_ass(s)},{_ts_ass(e)},Cap,,0,0,0,,{txt}")
    path.write_text(ass + "\n".join(ev) + "\n", encoding="utf-8")


def save_json(obj, path: Path):
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
