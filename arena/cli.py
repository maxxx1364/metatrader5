"""Command line for the Arena: python -m arena <command> ..."""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from arena import cards
from arena.report import parse_report
from arena.systems import (
    ROOT,
    STAGE1_CHECKS,
    SYSTEMS_DIR,
    load_all,
    load_config,
    load_system,
    rank,
    save_system,
)

TESTS = ("backtest", "out_of_sample", "forward")
OUT = ROOT / "output"


def _bool(text: str) -> bool | None:
    t = text.strip().lower()
    if t in ("yes", "y", "true", "1", "بله"):
        return True
    if t in ("no", "n", "false", "0", "خیر"):
        return False
    if t in ("?", "unknown", "none", ""):
        return None
    raise SystemExit(f"مقدار نامعتبر: {text} (yes / no / ?)")


def _value(text: str):
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return text


def cmd_new(a, base):
    system = {
        "id": a.id,
        "name": a.name,
        "symbol": a.symbol,
        "timeframe": a.timeframe,
        "source": a.source,
        "submitted_by": a.submitted_by,
        "stage1": {k: None for k in STAGE1_CHECKS} | {"notes": ""},
        "tests": {},
    }
    print("ساخته شد:", save_system({k: v for k, v in system.items() if v is not None}, base))


def cmd_stage1(a, base):
    s = load_system(a.id, base)
    for pair in a.checks:
        key, _, val = pair.partition("=")
        if key == "notes":
            s["stage1"]["notes"] = val
            continue
        if key not in STAGE1_CHECKS:
            raise SystemExit(f"کلید نامعتبر: {key}. مجاز: {', '.join(STAGE1_CHECKS)}, notes")
        s["stage1"][key] = _bool(val)
    save_system(s, base)
    print(json.dumps(s["stage1"], ensure_ascii=False, indent=2))


def cmd_import(a, base):
    s = load_system(a.id, base)
    metrics = parse_report(a.report)
    if not metrics.get("profit_factor"):
        raise SystemExit("پرافیت فاکتور در گزارش پیدا نشد؛ آیا این گزارش HTML استراتژی تستر MT5 است؟")
    if a.weeks is not None:
        metrics["weeks"] = a.weeks
    metrics["report_file"] = Path(a.report).name
    s.setdefault("tests", {})[a.test] = metrics
    save_system(s, base)
    print(json.dumps(metrics, ensure_ascii=False, indent=2))


def cmd_set(a, base):
    s = load_system(a.id, base)
    t = s.setdefault("tests", {}).setdefault(a.test, {})
    for pair in a.values:
        key, _, val = pair.partition("=")
        t[key] = _value(val)
    save_system(s, base)
    print(json.dumps(t, ensure_ascii=False, indent=2))


def _ranked(base):
    cfg = load_config()
    return cfg, rank(load_all(base), cfg["criteria"])


def cmd_leaderboard(a, base):
    cfg, entries = _ranked(base)
    updated = a.date or date.today().isoformat()
    out = Path(a.out)
    rows = []
    for e in entries:
        bt = (e.system.get("tests") or {}).get("backtest") or {}
        rows.append({
            "rank": e.rank,
            "id": e.id,
            "name": e.system["name"],
            "status": e.verdict.status,
            "status_label": e.verdict.label,
            "score": e.score,
            "profit_factor": bt.get("profit_factor"),
            "max_drawdown_pct": bt.get("max_drawdown_pct"),
            "total_trades": bt.get("total_trades"),
            "reasons": e.verdict.reasons,
            "warnings": e.verdict.warnings,
        })
        print(f"{e.rank:>3}  {e.score:>5}  {e.verdict.label:<22} {e.system['name']}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "leaderboard.json").write_text(
        json.dumps({"updated": updated, "systems": rows}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8")
    for p in cards.leaderboard_cards(entries, cfg, out, updated):
        print("کارت:", p)


def cmd_card(a, base):
    cfg, entries = _ranked(base)
    ids = [a.id] if a.id else [e.id for e in entries]
    by_id = {e.id: e for e in entries}
    for i in ids:
        if i not in by_id:
            raise SystemExit(f"سیستم پیدا نشد: {i}")
        print("کارت:", cards.system_card(by_id[i], cfg, Path(a.out) / f"system-{i}.png"))


def cmd_prop(a, base):
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for p in cards.prop_cards(load_config(), out):
        print("کارت:", p)


def cmd_posts(a, base):
    from arena import posts

    out = Path(a.out)
    for p in posts.render_content(Path(a.content), load_config(), out, video=not a.no_video):
        print("فایل:", p)
    print("پیش‌نمایش گرید:", posts.grid_preview(Path(a.content), out, out / "grid-preview.png"))


def cmd_telegram(a, base):
    from arena import telegram as tg

    try:
        if a.action == "check":
            info = tg.check()
            print(f"ربات: @{info['bot']}  کانال: {info['channel']}")
        elif a.action == "post":
            for d in a.paths:
                tg.publish_post_dir(Path(d))
                print("منتشر شد:", d)
        elif a.action == "photo":
            tg.send_photos([Path(p) for p in a.paths], a.caption or "")
            print("منتشر شد:", ", ".join(a.paths))
        elif a.action == "text":
            tg.send_text(" ".join(a.paths))
            print("پیام منتشر شد")
    except tg.TelegramError as e:
        raise SystemExit(f"خطای تلگرام: {e}")


def cmd_all(a, base):
    a.id = None
    cmd_leaderboard(a, base)
    cmd_card(a, base)
    cmd_prop(a, base)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="arena", description="موتور تست آرنای سیستم‌ها")
    p.add_argument("--systems-dir", default=str(SYSTEMS_DIR), help="پوشه‌ی سیستم‌ها")
    sub = p.add_subparsers(dest="cmd", required=True)

    n = sub.add_parser("new", help="ثبت سیستم جدید")
    n.add_argument("id")
    n.add_argument("--name", required=True)
    n.add_argument("--symbol")
    n.add_argument("--timeframe")
    n.add_argument("--source", help="مثلاً: اکسپرت شخصی، پیج فلانی")
    n.add_argument("--submitted-by")
    n.set_defaults(fn=cmd_new)

    s1 = sub.add_parser("stage1", help="ثبت نتیجه‌ی چک‌لیست مرحله ۱ (key=yes|no|?)")
    s1.add_argument("id")
    s1.add_argument("checks", nargs="+")
    s1.set_defaults(fn=cmd_stage1)

    im = sub.add_parser("import", help="خواندن گزارش HTML استراتژی تستر MT5")
    im.add_argument("id")
    im.add_argument("report")
    im.add_argument("--test", choices=TESTS, default="backtest")
    im.add_argument("--weeks", type=float, help="برای فوروارد تست: چند هفته گذشته")
    im.set_defaults(fn=cmd_import)

    st = sub.add_parser("set", help="ثبت دستی اعداد یک تست (key=value)")
    st.add_argument("id")
    st.add_argument("--test", choices=TESTS, required=True)
    st.add_argument("values", nargs="+")
    st.set_defaults(fn=cmd_set)

    for name, fn, help_ in (("leaderboard", cmd_leaderboard, "جدول رتبه‌بندی + کارت"),
                            ("card", cmd_card, "کارت نتیجه‌ی یک سیستم (یا همه)"),
                            ("prop", cmd_prop, "کاروسل آموزشی چالش‌های پراپ"),
                            ("all", cmd_all, "ساخت همه‌ی کارت‌ها")):
        c = sub.add_parser(name, help=help_)
        if name == "card":
            c.add_argument("id", nargs="?")
        if name in ("leaderboard", "all"):
            c.add_argument("--date", help="تاریخ نمایش‌داده‌شده روی جدول")
        c.add_argument("--out", default=str(OUT))
        c.set_defaults(fn=fn)
    ps = sub.add_parser("posts", help="ساخت پست‌ها و ریلزهای یک فایل محتوا")
    ps.add_argument("content", nargs="?", default=str(ROOT / "content" / "launch.json"))
    ps.add_argument("--out", default=str(OUT / "posts"))
    ps.add_argument("--no-video", action="store_true", help="فقط تصویر، بدون ساخت ویدئو")
    ps.set_defaults(fn=cmd_posts)

    tg = sub.add_parser("telegram", help="انتشار در کانال تلگرام")
    tg.add_argument("action", choices=["check", "post", "photo", "text"],
                    help="check: تست اتصال؛ post: پوشه‌ی پست؛ photo: تصویر؛ text: پیام متنی")
    tg.add_argument("paths", nargs="*", help="پوشه‌ی پست، فایل تصویر، یا متن پیام")
    tg.add_argument("--caption")
    tg.set_defaults(fn=cmd_telegram)
    return p


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    a.fn(a, Path(a.systems_dir))
    return 0
