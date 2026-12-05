"""Render content posts: carousel slides (4:5) and reels (9:16 video).

A content file (see content/launch.json) lists posts; each post has slides
made of optional blocks: kicker, title, body, bullets, stat, chart, note.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

from arena.cards import C, _check_mark, font, rtl, text_w, wrap

FEED = (1080, 1350)
REEL = (1080, 1920)
PAD = 80


# ---------------------------------------------------------------- blocks
def _lines(d, text, f, width):
    return wrap(d, text, f, width)


def _layout(d, slide: dict, width: int, size: tuple[int, int]) -> list[tuple]:
    """Return [(kind, payload, height)] for the slide's blocks."""
    big = slide.get("hook") or slide.get("cta")
    tall = size[1] > 1500
    t_size = (78 if big else 64) + (6 if tall else 0)
    blocks = []
    if slide.get("kicker"):
        blocks.append(("kicker", slide["kicker"], 64))
    if slide.get("stat"):
        blocks.append(("stat", slide, 270))
    if slide.get("title"):
        f = font(t_size, "Black")
        lines = _lines(d, slide["title"], f, width)
        blocks.append(("title", (lines, f), int(len(lines) * t_size * 1.45) + 10))
    if slide.get("chart"):
        blocks.append(("chart", slide, 640 if tall else 540))
    if slide.get("body"):
        f = font(40 if tall else 36)
        lines = _lines(d, slide["body"], f, width)
        blocks.append(("body", (lines, f), int(len(lines) * f.size * 1.65) + 20))
    if slide.get("bullets"):
        f = font(40 if tall else 36, "Bold")
        items = [_lines(d, b, f, width - 80) for b in slide["bullets"]]
        h = sum(int(len(it) * f.size * 1.5) + 34 for it in items)
        blocks.append(("bullets", (items, f, slide.get("numbered")), h + 10))
    if slide.get("note"):
        f = font(26)
        lines = _lines(d, slide["note"], f, width)
        blocks.append(("note", (lines, f), int(len(lines) * f.size * 1.6) + 30))
    return blocks


def _draw_blocks(img, d, blocks, right, y, width, centered):
    cx = img.width // 2
    for kind, p, h in blocks:
        if kind == "kicker":
            if centered:
                rtl(d, (cx, y), p, font(34, "Bold"), C["gold"], anchor="ma")
            else:
                rtl(d, (right, y), p, font(34, "Bold"), C["gold"])
        elif kind == "stat":
            col = C[p.get("stat_color", "gold")]
            size = 220
            while text_w(d, p["stat"], font(size, "Black")) > width and size > 90:
                size -= 10
            rtl(d, (cx, y + (220 - size) // 2), p["stat"], font(size, "Black"), col, anchor="ma")
        elif kind == "title":
            lines, f = p
            yy = y
            for line in lines:
                if centered:
                    rtl(d, (cx, yy), line, f, C["text"], anchor="ma")
                else:
                    rtl(d, (right, yy), line, f, C["text"])
                yy += int(f.size * 1.45)
        elif kind == "chart":
            _stop_hunt(img, (right - width, y, right, y + h - 30), p.get("chart_stage", 3))
        elif kind == "body":
            lines, f = p
            yy = y + 10
            for line in lines:
                if centered:
                    rtl(d, (cx, yy), line, f, C["muted"], anchor="ma")
                else:
                    rtl(d, (right, yy), line, f, C["muted"])
                yy += int(f.size * 1.65)
        elif kind == "bullets":
            items, f, numbered = p
            yy = y + 10
            for i, lines in enumerate(items, 1):
                if numbered:
                    d.ellipse([right - 52, yy - 2, right, yy + 50], fill=C["gold"])
                    rtl(d, (right - 26, yy + 24), str(i), font(30, "Black"), C["bg"], anchor="mm")
                else:
                    _check_mark(d, right - 22, yy + 24, True)
                yy2 = yy
                for line in lines:
                    rtl(d, (right - 76, yy2), line, f, C["text"])
                    yy2 += int(f.size * 1.5)
                yy = yy2 + 34
        elif kind == "note":
            lines, f = p
            yy = y + 20
            for line in lines:
                rtl(d, (cx, yy), line, f, C["muted"], anchor="ma")
                yy += int(f.size * 1.6)
        y += h
    return y


# ---------------------------------------------------------------- chart
_CANDLES = [  # (open, high, low, close) on a 0-100 price scale
    (70, 74, 62, 64), (64, 66, 52, 55), (55, 58, 41, 44), (44, 50, 40, 48),
    (48, 60, 46, 58), (58, 63, 49, 51), (51, 53, 41, 43), (43, 52, 41, 50),
    (50, 57, 47, 55), (55, 56, 44, 46), (46, 48, 40.5, 42),
    (42, 44, 22, 41),                      # stop hunt wick
    (41, 56, 40, 55), (55, 68, 53, 66), (66, 80, 64, 78),
]
_SUPPORT = 40.0
_HUNT = 11


def _stop_hunt(img: Image.Image, box, stage: int):
    """Support with stops beneath (1), the sweep (2), entry after reclaim (3)."""
    x0, y0, x1, y1 = box
    d = ImageDraw.Draw(img, "RGBA")
    d.rounded_rectangle(box, radius=24, fill=C["panel"])
    px0, px1 = x0 + 50, x1 - 50
    py0, py1 = y0 + 40, y1 - 115

    def py(p):
        return py1 - (p - 5) / (82 - 5) * (py1 - py0)

    n = len(_CANDLES) if stage >= 2 else _HUNT
    step = (px1 - px0) / len(_CANDLES)
    sy = py(_SUPPORT)

    # stop-loss pool below support
    d.rectangle([px0, sy + 8, px1, py(27)], fill=C["red"] + (40,))
    for i in range(16):
        sx = px0 + 30 + i * (px1 - px0 - 60) / 15
        d.line([(sx, sy + 26), (sx + 18, sy + 26)], fill=C["red"] + (200,), width=4)
    d.line([(px0, sy), (px1, sy)], fill=C["gold"], width=4)
    # legend, bottom-left (the sweep happens on the right side)
    lf = font(28, "Bold")
    ly = y1 - 30
    d.line([(px0, ly - 46), (px0 + 40, ly - 46)], fill=C["gold"], width=5)
    rtl(d, (px0 + 52, ly - 62), "حمایت واضح؛ همه می‌بیننش", lf, C["gold"], anchor="la")
    d.rectangle([px0, ly - 14, px0 + 40, ly + 2], fill=C["red"] + (120,))
    rtl(d, (px0 + 52, ly - 24), "حد ضررهای گله", lf, C["red"], anchor="la")

    for i, (o, h, l, c) in enumerate(_CANDLES[:n]):
        cx = px0 + step * (i + 0.5)
        col = C["green"] if c >= o else C["red"]
        d.line([(cx, py(h)), (cx, py(l))], fill=col, width=4)
        top, bot = py(max(o, c)), py(min(o, c))
        d.rectangle([cx - step * 0.3, top, cx + step * 0.3, max(bot, top + 3)], fill=col)

    hx = px0 + step * (_HUNT + 0.5)
    if stage >= 2:
        wy = py(_CANDLES[_HUNT][2])
        d.ellipse([hx - 26, wy - 26, hx + 26, wy + 26], outline=C["text"], width=4)
        rtl(d, (hx - 40, wy - 22), "شکار!", font(38, "Black"), C["text"], anchor="ra")
    if stage == 4:
        # our stop: beyond the obvious level, plus extra room past the sweep
        oy = py(_CANDLES[_HUNT][2] - 6)
        for xx in range(int(px0), int(px1), 28):
            d.line([(xx, oy), (xx + 16, oy)], fill=C["blue"], width=5)
        lf = font(30, "Black")
        label = "حد ضرر ما: نقطه‌ی امن + فضای اضافه"
        lw = text_w(d, label, lf)
        d.rounded_rectangle([px1 - lw - 20, oy + 10, px1 + 4, oy + 58], radius=10, fill=C["bg"] + (230,))
        rtl(d, (px1 - 6, oy + 16), label, lf, C["blue"])
    if stage == 3:
        ex = px0 + step * (_HUNT + 1.5)
        ey = py(_CANDLES[_HUNT + 1][0])
        d.polygon([(ex, ey + 4), (ex - 20, ey + 40), (ex + 20, ey + 40)], fill=C["green"])
        lf = font(30, "Black")
        label = "ورود ما، بعد از برگشت"
        lw = text_w(d, label, lf)
        lx, ly = min(ex + 30, px1), py1 - 40
        d.rounded_rectangle([lx - lw - 16, ly - 8, lx + 12, ly + 44], radius=10, fill=C["bg"] + (230,))
        rtl(d, (lx, ly), label, lf, C["green"], anchor="ra")


# ---------------------------------------------------------------- slides
_GOLD_THEME = {"bg": (227, 179, 65), "text": (13, 17, 23), "muted": (60, 50, 25),
               "gold": (13, 17, 23), "line": (180, 140, 50), "panel": (240, 200, 100)}


def render_slide(slide: dict, size: tuple[int, int], cfg: dict, index: int, total: int,
                 kind: str) -> Image.Image:
    if slide.get("theme") != "gold":
        return _render_slide(slide, size, cfg, index, total, kind)
    saved = {k: C[k] for k in _GOLD_THEME}
    C.update(_GOLD_THEME)
    try:
        return _render_slide(slide, size, cfg, index, total, kind)
    finally:
        C.update(saved)


def _render_slide(slide: dict, size: tuple[int, int], cfg: dict, index: int, total: int,
                  kind: str) -> Image.Image:
    W, H = size
    img = Image.new("RGB", size, C["bg"])
    d = ImageDraw.Draw(img)
    reel = H > 1500
    width = W - 2 * PAD
    right = W - PAD

    # top band: brand (reels keep it lower, below the status/progress bar area)
    top = 150 if reel else 60
    rtl(d, (right, top), cfg["page_name"], font(32, "Black"), C["gold"])
    d.text((PAD, top + 6), cfg["page_handle"], font=font(26), fill=C["muted"], anchor="la")
    d.line([(PAD, top + 58), (right, top + 58)], fill=C["line"], width=2)

    centered = bool(slide.get("hook") or slide.get("cta") or slide.get("stat"))
    blocks = _layout(d, slide, width, size)
    content_h = sum(h for _, _, h in blocks)
    # reels: keep text clear of the caption/buttons overlay at the bottom
    area_top, area_bot = (top + 90, H - 420) if reel else (top + 90, H - 110)
    y = area_top + max(0, (area_bot - area_top - content_h) // 2)
    if slide.get("hook"):
        d.rectangle([W // 2 - 60, y - 40, W // 2 + 60, y - 32], fill=C["gold"])
    _draw_blocks(img, d, blocks, right, y, width, centered)

    if slide.get("cta"):
        cy = area_bot - 40
        rtl(d, (W // 2, cy), "فالو کن: " + cfg["page_handle"], font(34, "Bold"), C["gold"], anchor="ma")

    # carousel progress dots
    if not reel and total > 1:
        r, gap = 7, 26
        x = W // 2 + (total - 1) * gap // 2
        for i in range(total):
            fill = C["gold"] if i == index else C["line"]
            d.ellipse([x - r, H - 60 - r, x + r, H - 60 + r], fill=fill)
            x -= gap
    if not reel and index < total - 1:
        rtl(d, (PAD, H - 74), "ورق بزن", font(24), C["muted"], anchor="la")
    return img


def _duration(slide: dict) -> float:
    chars = sum(len(slide.get(k) or "") for k in ("kicker", "title", "body", "note"))
    chars += sum(len(b) for b in slide.get("bullets") or [])
    base = 2.2 + chars * 0.055
    if slide.get("chart"):
        base += 1.5
    return round(min(max(base, 2.8), 8.0), 2)


def make_reel(frames: list[Path], durations: list[float], out: Path, fade: float = 0.35):
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg پیدا نشد؛ برای ساخت ویدئوی ریلز لازم است.")
    args = ["ffmpeg", "-y", "-loglevel", "error"]
    for f, dur in zip(frames, durations):
        args += ["-loop", "1", "-t", f"{dur + fade:.2f}", "-i", str(f)]
    chain, prev, offset = [], "[0:v]", 0.0
    for i in range(1, len(frames)):
        offset += durations[i - 1]
        label = f"[v{i}]"
        chain.append(f"{prev}[{i}:v]xfade=transition=fade:duration={fade}:offset={offset:.2f}{label}")
        prev = label
    filt = ";".join(chain) + (";" if chain else "") + f"{prev}format=yuv420p[out]"
    args += ["-filter_complex", filt, "-map", "[out]", "-r", "30",
             "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-movflags", "+faststart", str(out)]
    subprocess.run(args, check=True)


def render_content(path: Path, cfg: dict, out_dir: Path, video: bool = True) -> list[Path]:
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    made = []
    for n, post in enumerate(spec["posts"], 1):
        pdir = out_dir / post["id"]
        pdir.mkdir(parents=True, exist_ok=True)
        slides = post["slides"]
        (pdir / "caption.txt").write_text(post["caption"] + "\n", encoding="utf-8")
        if post["kind"] == "reel":
            frames, durs = [], []
            for i, s in enumerate(slides):
                img = render_slide(s, REEL, cfg, i, len(slides), "reel")
                f = pdir / f"frame-{i + 1:02d}.png"
                img.save(f, optimize=True)
                frames.append(f)
                durs.append(_duration(s))
            # grid cover: Instagram shows reels as a 4:5 crop in the profile grid
            render_slide(slides[0], FEED, cfg, 0, 1, "reel-cover").save(pdir / "cover.png", optimize=True)
            made.append(pdir / "cover.png")
            if video:
                out = pdir / f"{post['id']}.mp4"
                make_reel(frames, durs, out)
                made.append(out)
        else:
            for i, s in enumerate(slides):
                f = pdir / f"slide-{i + 1:02d}.png"
                render_slide(s, FEED, cfg, i, len(slides), "carousel").save(f, optimize=True)
                made.append(f)
    return made


def grid_preview(path: Path, out_dir: Path, out: Path):
    """3x3 profile grid as it will look once all posts are published (newest first)."""
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    posts = list(reversed(spec["posts"]))[:9]
    tw, th = 360, 450
    grid = Image.new("RGB", (tw * 3 + 8, th * 3 + 8), (255, 255, 255))
    for i, p in enumerate(posts):
        pdir = out_dir / p["id"]
        src = pdir / ("cover.png" if p["kind"] == "reel" else "slide-01.png")
        im = Image.open(src).resize((tw, th))
        grid.paste(im, ((i % 3) * (tw + 4), (i // 3) * (th + 4)))
    grid.save(out, optimize=True)
    return out
