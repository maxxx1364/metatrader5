"""Read a MetaTrader 5 Strategy Tester report (HTML export) into metrics.

Works with reports from an English or a Persian MT5 terminal.
"""

from __future__ import annotations

import html
import re
from datetime import date
from pathlib import Path

_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.IGNORECASE | re.DOTALL)
_TAG = re.compile(r"<[^>]+>")
# thousands separators seen in MT5 reports: space, no-break space, comma
_SEP = "\\s\u00a0,"
_NUM = re.compile(rf"-?\d[\d{_SEP}]*(?:\.\d+)?")
_PCT = re.compile(rf"(-?\d[\d{_SEP}]*(?:\.\d+)?)\s*%")
# zero-width non-joiner and bidi control marks the Persian terminal inserts
_BIDI = re.compile("[\u200c\u200e\u200f\u202a-\u202e\u2066-\u2069]")

ALIASES = {
    "symbol": ("symbol", "نماد"),
    "period": ("period", "تناوب"),
    "initial deposit": ("initial deposit", "سپردهی اولیه"),
    "total net profit": ("total net profit", "کل سود خالص"),
    "profit factor": ("profit factor", "ضریب سود"),
    "recovery factor": ("recovery factor", "ضریب بازگشت سرمایه"),
    "sharpe ratio": ("sharpe ratio", "sharpe نسبت"),
    "expected payoff": ("expected payoff", "بازده مورد انتظار"),
    "equity drawdown relative": ("equity drawdown relative", "درادون نسبی موجودی"),
    "equity drawdown maximal": ("equity drawdown maximal", "ماکسیمم درادون موجودی"),
    "balance drawdown relative": ("balance drawdown relative", "درادون نسبی بالانس"),
    "total trades": ("total trades", "کل معاملهها"),
    "profit trades (% of total)": ("profit trades (% of total)", "معاملات سودآور - درصد از کل"),
    "history quality": ("history quality", "کیفیت تاریخچه"),
}


def _decode(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    if raw[:2] in (b"<\x00", b"\x00<"):
        return raw.decode("utf-16-le" if raw[1] == 0 else "utf-16-be")
    return raw.decode("utf-8-sig", errors="replace")


def _cells(text: str) -> list[str]:
    out = []
    for m in _CELL.finditer(text):
        value = _BIDI.sub("", html.unescape(_TAG.sub("", m.group(1))))
        out.append(" ".join(value.split()))
    return out


def _labelled(cells: list[str]) -> dict[str, str]:
    """Map 'Label:' cells to the first non-empty cell that follows."""
    found: dict[str, str] = {}
    for i, cell in enumerate(cells):
        if not cell.endswith(":"):
            continue
        label = cell[:-1].strip().lower()
        for nxt in cells[i + 1 : i + 4]:
            if nxt and not nxt.endswith(":"):
                found.setdefault(label, nxt)
                break
    return found


def _clean(token: str) -> float:
    return float(re.sub(rf"[{_SEP}]", "", token))


def _first(value: str | None) -> float | None:
    if not value:
        return None
    m = _NUM.search(value)
    return _clean(m.group(0)) if m else None


def _percent(value: str | None) -> float | None:
    """'1 234.56 (12.34%)' or '12.34% (1,234.56)' -> 12.34"""
    if not value:
        return None
    m = _PCT.search(value)
    return _clean(m.group(1)) if m else None


def _years(period: str | None) -> float | None:
    if not period:
        return None
    dates = re.findall(r"(\d{4})\.(\d{2})\.(\d{2})", period)
    if len(dates) < 2:
        return None
    (y1, m1, d1), (y2, m2, d2) = dates[0], dates[-1]
    days = (date(int(y2), int(m2), int(d2)) - date(int(y1), int(m1), int(d1))).days
    return round(days / 365.25, 2)


def parse_report(path: str | Path) -> dict:
    """Return the Arena metrics found in an MT5 tester HTML report."""
    raw = _labelled(_cells(_decode(Path(path).read_bytes())))
    f: dict[str, str] = {}
    for key, names in ALIASES.items():
        for name in names:
            if name in raw:
                f[key] = raw[name]
                break

    deposit = _first(f.get("initial deposit"))
    net = _first(f.get("total net profit"))

    dd = _percent(f.get("equity drawdown relative"))
    if dd is None:
        dd = _percent(f.get("equity drawdown maximal"))
    if dd is None:
        dd = _percent(f.get("balance drawdown relative"))

    metrics = {
        "symbol": f.get("symbol"),
        "period": f.get("period"),
        "years": _years(f.get("period")),
        "initial_deposit": deposit,
        "net_profit": net,
        "net_profit_pct": round(net / deposit * 100, 2) if net is not None and deposit else None,
        "profit_factor": _first(f.get("profit factor")),
        "recovery_factor": _first(f.get("recovery factor")),
        "sharpe_ratio": _first(f.get("sharpe ratio")),
        "expected_payoff": _first(f.get("expected payoff")),
        "max_drawdown_pct": dd,
        "total_trades": _first(f.get("total trades")),
        "win_rate_pct": _percent(f.get("profit trades (% of total)")),
        "history_quality": f.get("history quality"),
    }
    if metrics["total_trades"] is not None:
        metrics["total_trades"] = int(metrics["total_trades"])
    return {k: v for k, v in metrics.items() if v is not None}
