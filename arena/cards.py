"""Render Instagram cards (1080x1350, 4:5) in Persian, right-to-left."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from arena.systems import STAGE1_CHECKS, Entry

W, H = 1080, 1350
PAD = 72
FONT_DIR = Path(__file__).resolve().parent / "assets" / "fonts"

C = {
    "bg": (13, 17, 23),
    "panel": (22, 27, 34),
    "line": (48, 54, 61),
    "text": (230, 237, 243),
    "muted": (139, 148, 158),
    "gold": (227, 179, 65),
    "green": (63, 185, 80),
    "amber": (210, 153, 34),
    "red": (248, 81, 73),
    "blue": (88, 166, 255),
    "gray": (139, 148, 158),
}

_fonts: dict = {}


def font(size: int, weight: str = "Regular") -> ImageFont.FreeTypeFont:
    key = (size, weight)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(str(FONT_DIR / f"Vazirmatn-FD-{weight}.ttf"), size)
    return _fonts[key]


def rtl(d: ImageDraw.ImageDraw, xy, text, f, fill, anchor="ra"):
    d.text(xy, str(text), font=f, fill=fill, anchor=anchor, direction="rtl", language="fa")


def text_w(d: ImageDraw.ImageDraw, text: str, f) -> float:
    return d.textlength(text, font=f, direction="rtl", language="fa")


def wrap(d: ImageDraw.ImageDraw, text: str, f, width: int) -> list[str]:
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if cur and text_w(d, trial, f) > width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def paragraph(d, x_right, y, text, f, fill, width, gap=1.55) -> int:
    for line in wrap(d, text, f, width):
        rtl(d, (x_right, y), line, f, fill)
        y += int(f.size * gap)
    return y


def fmt(v, suffix="") -> str:
    if v is None:
        return "—"
    if isinstance(v, float):
        v = f"{v:,.2f}".rstrip("0").rstrip(".")
    return f"{v}{suffix}"


def _canvas(cfg: dict) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W, H), C["bg"])
    d = ImageDraw.Draw(img)
    rtl(d, (W - PAD, 64), cfg["page_name"], font(34, "Black"), C["gold"])
    d.text((PAD, 70), cfg["page_handle"], font=font(28), fill=C["muted"], anchor="la")
    d.line([(PAD, 124), (W - PAD, 124)], fill=C["line"], width=2)
    return img, d


def _footer(d, text="نتایج گذشته تضمین سود آینده نیست. این محتوا توصیه‌ی سرمایه‌گذاری نیست."):
    d.line([(PAD, H - 110), (W - PAD, H - 110)], fill=C["line"], width=2)
    rtl(d, (W // 2, H - 72), text, font(22), C["muted"], anchor="ma")


def _stamp(img: Image.Image, label: str, color, center, angle=-12):
    tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    size = 54
    f = font(size, "Black")
    while text_w(tmp, label, f) > 300 and size > 30:
        size -= 2
        f = font(size, "Black")
    tw = int(text_w(tmp, label, f))
    w, h = tw + 80, 120
    layer = Image.new("RGBA", (w + 20, h + 20), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    ld.rounded_rectangle([10, 10, w + 10, h + 10], radius=18, outline=color + (255,), width=7)
    ld.rounded_rectangle([22, 22, w - 2, h - 2], radius=12, outline=color + (140,), width=2)
    rtl(ld, ((w + 20) // 2, (h + 20) // 2), label, f, color + (255,), anchor="mm")
    layer = layer.rotate(angle, expand=True, resample=Image.BICUBIC)
    img.paste(layer, (center[0] - layer.width // 2, center[1] - layer.height // 2), layer)


def _watermark(img: Image.Image, text="نمونه — داده‌ی ساختگی"):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    rtl(ld, (W // 2, H // 2), text, font(96, "Black"), (248, 81, 73, 70), anchor="mm")
    layer = layer.rotate(30, resample=Image.BICUBIC)
    img.paste(layer, (0, 0), layer)


def _check_mark(d, x, y, state):
    """state: True pass, False fail, None unknown. (x, y) = circle centre."""
    color = {True: C["green"], False: C["red"], None: C["gray"]}[state]
    d.ellipse([x - 15, y - 15, x + 15, y + 15], outline=color, width=4)
    if state is True:
        d.line([(x - 7, y), (x - 2, y + 6), (x + 8, y - 6)], fill=color, width=4)
    elif state is False:
        d.line([(x - 6, y - 6), (x + 6, y + 6)], fill=color, width=4)
        d.line([(x - 6, y + 6), (x + 6, y - 6)], fill=color, width=4)
    else:
        d.ellipse([x - 3, y - 3, x + 3, y + 3], fill=color)


def _stage_states(status: str) -> tuple[str, str]:
    s1 = {"stage1": "run", "rejected_stage1": "fail"}.get(status, "pass")
    if status in ("stage1", "rejected_stage1"):
        s2 = "wait"
    elif status == "rejected_stage2":
        s2 = "fail"
    elif status in ("approved", "conditional"):
        s2 = "pass"
    else:
        s2 = "run"
    return s1, s2


_PILL = {
    "pass": ("قبول", "green"),
    "fail": ("رد", "red"),
    "run": ("در جریان", "blue"),
    "wait": ("در انتظار", "gray"),
}


def system_card(entry: Entry, cfg: dict, out: Path) -> Path:
    s, v = entry.system, entry.verdict
    img, d = _canvas(cfg)
    right = W - PAD

    rtl(d, (right, 160), f"پرونده‌ی سیستم  •  رتبه {entry.rank}", font(28), C["muted"])
    y = 210
    for line in wrap(d, s["name"], font(62, "Black"), 620)[:2]:
        rtl(d, (right, y), line, font(62, "Black"), C["text"])
        y += 82
    meta = "  •  ".join(x for x in (s.get("symbol"), s.get("timeframe"), s.get("source")) if x)
    if meta:
        rtl(d, (right, y + 6), meta, font(28), C["muted"])
    _stamp(img, v.short, C[v.color], (235, 285))

    # stage pills
    y = 430
    pw = (W - 2 * PAD - 24) // 2
    for i, (title, state) in enumerate(zip(("مرحله ۱: وجود سیگنال", "مرحله ۲: سوددهی"),
                                           _stage_states(v.status))):
        x1 = right - i * (pw + 24)
        label, col = _PILL[state]
        d.rounded_rectangle([x1 - pw, y, x1, y + 96], radius=20, fill=C["panel"],
                            outline=C[col], width=3)
        rtl(d, (x1 - 28, y + 18), title, font(27, "Bold"), C["text"])
        rtl(d, (x1 - 28, y + 56), label, font(25), C[col])

    # metrics grid
    bt = (s.get("tests") or {}).get("backtest") or {}
    cells = [
        ("پرافیت فاکتور", fmt(bt.get("profit_factor"))),
        ("حداکثر افت سرمایه", fmt(bt.get("max_drawdown_pct"), "٪")),
        ("تعداد معاملات", fmt(bt.get("total_trades"))),
        ("درصد برد", fmt(bt.get("win_rate_pct"), "٪")),
        ("سود خالص", fmt(bt.get("net_profit_pct"), "٪")),
        ("فاکتور ریکاوری", fmt(bt.get("recovery_factor"))),
    ]
    y0 = 566
    if v.status in ("stage1", "rejected_stage1"):
        rtl(d, (right, y0), "چک‌لیست مرحله ۱", font(32, "Bold"), C["text"])
        yy = y0 + 70
        stage1 = s.get("stage1", {})
        for key, text in STAGE1_CHECKS.items():
            _check_mark(d, right - 16, yy + 20, stage1.get(key))
            rtl(d, (right - 52, yy), text, font(30), C["text"])
            yy += 72
        y_after = yy + 10
    else:
        cw, ch = (W - 2 * PAD - 24) // 2, 118
        for i, (label, value) in enumerate(cells):
            col, row = i % 2, i // 2
            x1 = right - col * (cw + 24)
            yy = y0 + row * (ch + 18)
            d.rounded_rectangle([x1 - cw, yy, x1, yy + ch], radius=18, fill=C["panel"])
            rtl(d, (x1 - 26, yy + 18), label, font(25), C["muted"])
            rtl(d, (x1 - 26, yy + 54), value, font(42, "Black"), C["text"])
        y_after = y0 + 3 * (ch + 18) + 6
        if bt.get("period"):
            rtl(d, (right, y_after), f"دوره‌ی بک‌تست: {bt['period']}", font(23), C["muted"])
            y_after += 46

    # reasons / warnings
    notes = v.reasons or v.warnings
    if notes:
        col = C["red"] if v.reasons else C["amber"]
        title = "دلیل رد:" if v.reasons else "هشدار:"
        rtl(d, (right, y_after + 4), title, font(28, "Bold"), col)
        yy = y_after + 50
        for n in notes[:3]:
            yy = paragraph(d, right - 4, yy, f"• {n}", font(26), C["text"], W - 2 * PAD - 10, gap=1.45)

    # score bar
    yb = H - 200
    rtl(d, (right, yb), "امتیاز آرنا", font(30, "Bold"), C["text"])
    d.text((PAD, yb + 2), f"{entry.score:g} / 100", font=font(30, "Black"), fill=C["gold"], anchor="la")
    bar_y = yb + 52
    d.rounded_rectangle([PAD, bar_y, right, bar_y + 18], radius=9, fill=C["panel"])
    filled = int((right - PAD) * entry.score / 100)
    if filled > 18:
        d.rounded_rectangle([right - filled, bar_y, right, bar_y + 18], radius=9, fill=C["gold"])

    _footer(d)
    if s.get("demo"):
        _watermark(img)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, optimize=True)
    return out


def leaderboard_cards(entries: list[Entry], cfg: dict, out_dir: Path, updated: str,
                      per_page: int = 10) -> list[Path]:
    pages = [entries[i : i + per_page] for i in range(0, len(entries), per_page)] or [[]]
    paths = []
    right = W - PAD
    # column anchors measured from the right edge
    col_rank, col_name, col_status = right - 10, right - 70, right - 380
    col_pf, col_dd, col_score = 350, 225, PAD + 10
    for p, page in enumerate(pages, 1):
        img, d = _canvas(cfg)
        rtl(d, (right, 160), "جدول رتبه‌بندی سیستم‌ها", font(56, "Black"), C["text"])
        sub = f"به‌روزرسانی: {updated}"
        if len(pages) > 1:
            sub += f"  •  صفحه {p} از {len(pages)}"
        rtl(d, (right, 248), sub, font(26), C["muted"])

        y = 320
        d.rounded_rectangle([PAD, y, right, y + 64], radius=14, fill=C["panel"])
        hf, hc = font(24, "Bold"), C["muted"]
        rtl(d, (col_rank, y + 32), "رتبه", hf, hc, anchor="rm")
        rtl(d, (col_name, y + 32), "سیستم", hf, hc, anchor="rm")
        rtl(d, (col_status, y + 32), "وضعیت", hf, hc, anchor="rm")
        rtl(d, (col_pf, y + 32), "PF", hf, hc, anchor="mm")
        rtl(d, (col_dd, y + 32), "افت", hf, hc, anchor="mm")
        rtl(d, (col_score, y + 32), "امتیاز", hf, hc, anchor="lm")

        y += 80
        row_h = 78
        for e in page:
            bt = (e.system.get("tests") or {}).get("backtest") or {}
            cy = y + row_h // 2
            if e.rank <= 3 and e.verdict.status in ("approved", "conditional"):
                d.rounded_rectangle([PAD, y + 4, right, y + row_h - 4], radius=14,
                                    outline=C["gold"], width=2)
            rtl(d, (col_rank, cy), str(e.rank), font(32, "Black"), C["gold"], anchor="rm")
            name = e.system["name"]
            nf = font(28, "Bold")
            while text_w(d, name, nf) > 290 and len(name) > 4:
                name = name[:-2]
            if name != e.system["name"]:
                name = name.rstrip() + "…"
            rtl(d, (col_name, cy), name, nf, C["text"], anchor="rm")
            dot_x = col_status - 8
            d.ellipse([dot_x - 8, cy - 8, dot_x + 8, cy + 8], fill=C[e.verdict.color])
            rtl(d, (dot_x - 20, cy), e.verdict.short, font(24), C[e.verdict.color], anchor="rm")
            rtl(d, (col_pf, cy), fmt(bt.get("profit_factor")), font(26), C["text"], anchor="mm")
            rtl(d, (col_dd, cy), fmt(bt.get("max_drawdown_pct"), "٪"), font(26), C["text"], anchor="mm")
            score_txt = fmt(e.score) if e.verdict.scored else "—"
            rtl(d, (col_score, cy), score_txt, font(30, "Black"), C["gold"], anchor="lm")
            d.line([(PAD + 20, y + row_h), (right - 20, y + row_h)], fill=C["line"], width=1)
            y += row_h

        if not page:
            rtl(d, (W // 2, 600), "هنوز سیستمی ثبت نشده", font(34), C["muted"], anchor="ma")

        _footer(d, "امتیاز از روی معیارهای ثابت و عمومی آرنا محاسبه می‌شود. توصیه‌ی سرمایه‌گذاری نیست.")
        if any(e.system.get("demo") for e in page):
            _watermark(img)
        path = out_dir / f"leaderboard-{p}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        img.save(path, optimize=True)
        paths.append(path)
    return paths


def prop_cards(cfg: dict, out_dir: Path) -> list[Path]:
    """Carousel about prop challenges: the honest numbers, then the upside."""
    fail = cfg["prop_fail_rate_percent"]
    firm = cfg["prop_firm_name"]
    disc = cfg["discount_percent"]
    code = cfg.get("discount_code") or "کد در بیو"
    right = W - PAD
    width = W - 2 * PAD
    paths = []
    out_dir.mkdir(parents=True, exist_ok=True)

    # 1. the hard truth
    img, d = _canvas(cfg)
    rtl(d, (right, 190), "حقیقتِ چالش‌های پراپ", font(64, "Black"), C["text"])
    rtl(d, (W // 2, 360), f"{fail}٪", font(260, "Black"), C["red"], anchor="ma")
    paragraph(d, right, 720,
              f"تقریباً {fail} درصد از شرکت‌کننده‌های چالش‌های پراپ موفق نمی‌شوند.",
              font(44, "Bold"), C["text"], width)
    paragraph(d, right, 900,
              "این عدد را پنهان نمی‌کنیم. اگر کسی به شما گفت قبولی در چالش آسان است، "
              "یا تجربه ندارد یا چیزی به شما می‌فروشد.",
              font(32), C["muted"], width)
    _footer(d)
    paths.append(out_dir / "prop-1.png")
    img.save(paths[-1], optimize=True)

    # 2. the upside
    img, d = _canvas(cfg)
    rtl(d, (right, 190), "پس چرا ارزش امتحان دارد؟", font(58, "Black"), C["text"])
    points = [
        ("ریسک محدود و از قبل معلوم",
         "بیشترین چیزی که از دست می‌دهید هزینه‌ی ثبت‌نام چالش است، نه سرمایه‌ی شخصی‌تان."),
        ("ترید واقعی با مبلغی ناچیز",
         "شانس خودتان را در شرایط واقعی بازار امتحان می‌کنید، بدون این‌که مجبور باشید "
         "صدها میلیون تومان در این مسیر به خطر بیندازید."),
        ("محک صادقانه",
         "قوانین چالش (حد ضرر روزانه و کلی) نشان می‌دهد سیستم و انضباط شما واقعاً "
         "جواب می‌دهد یا نه."),
    ]
    y = 340
    for title, body in points:
        d.rounded_rectangle([PAD, y, right, y + 250], radius=22, fill=C["panel"])
        d.rectangle([right - 8, y + 30, right, y + 220], fill=C["green"])
        rtl(d, (right - 36, y + 30), title, font(38, "Bold"), C["green"])
        paragraph(d, right - 36, y + 98, body, font(29), C["text"], width - 70, gap=1.5)
        y += 280
    _footer(d)
    paths.append(out_dir / "prop-2.png")
    img.save(paths[-1], optimize=True)

    # 3. the arena rule
    img, d = _canvas(cfg)
    rtl(d, (right, 190), "قانون آرنا", font(64, "Black"), C["gold"])
    y = paragraph(d, right, 320,
                  "با سیستمی وارد چالش شوید که هر دو مرحله‌ی آرنا را قبول شده باشد. "
                  "بدون سیستمِ تست‌شده، شرکت در چالش بیشتر شبیه شرط‌بندی است.",
                  font(36, "Bold"), C["text"], width)
    tips = [
        "هزینه‌ی چالش را هزینه‌ی آموزش در نظر بگیرید، نه سرمایه‌گذاری.",
        "در هر معامله فقط ۰.۵ تا ۱ درصد ریسک کنید.",
        "حد ضرر روزانه‌ی چالش را مقدس بدانید.",
        "اگر رد شدید، اول داده‌ها را بررسی کنید و بعد دوباره شرکت کنید.",
    ]
    y += 40
    for t in tips:
        _check_mark(d, right - 16, y + 24, True)
        y = paragraph(d, right - 56, y, t, font(31), C["text"], width - 60, gap=1.5) + 26
    _footer(d)
    paths.append(out_dir / "prop-3.png")
    img.save(paths[-1], optimize=True)

    # 4. the offer, with disclosure
    img, d = _canvas(cfg)
    rtl(d, (W // 2, 200), f"{disc}٪ تخفیف", font(120, "Black"), C["gold"], anchor="ma")
    rtl(d, (W // 2, 380), f"شرکت در چالش‌های {firm}", font(44, "Bold"), C["text"], anchor="ma")
    box_w, box_y = 640, 520
    d.rounded_rectangle([(W - box_w) // 2, box_y, (W + box_w) // 2, box_y + 150], radius=26,
                        outline=C["gold"], width=4)
    rtl(d, (W // 2, box_y + 22), "کد معرف هنگام ثبت‌نام", font(28), C["muted"], anchor="ma")
    # Latin-digit font: the code must be typed exactly as shown, with ASCII digits
    code_font = ImageFont.truetype(str(FONT_DIR / "Vazirmatn-Latin-Black.ttf"), 52)
    rtl(d, (W // 2, box_y + 66), code, code_font, C["text"], anchor="ma")
    paragraph(d, right, 760,
              f"یادآوری: حدود {fail}٪ شرکت‌کننده‌ها قبول نمی‌شوند. تخفیف، ریسکتان را "
              "کمتر می‌کند، اما جای سیستمِ تست‌شده را نمی‌گیرد.",
              font(31), C["text"], width)
    d.rounded_rectangle([PAD, 990, right, 1180], radius=20, fill=C["panel"])
    paragraph(d, right - 30, 1012,
              "شفافیت: آرنای سیستم‌ها از خرید با این کد درآمد دارد. این همکاری "
              "هیچ تأثیری روی نتیجه‌ی تست سیستم‌ها ندارد و روش تست همیشه عمومی است.",
              font(26), C["muted"], width - 60, gap=1.5)
    _footer(d)
    paths.append(out_dir / "prop-4.png")
    img.save(paths[-1], optimize=True)
    return paths
