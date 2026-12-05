"""Read a MetaTrader 5 Strategy Tester report (HTML export) into metrics."""

from __future__ import annotations

import html
import re
from datetime import date
from pathlib import Path

_CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.IGNORECASE | re.DOTALL)
_TAG = re.compile(r"<[^>]+>")
_NUM = re.compile(r"-?\d[\d\s ]*(?:\.\d+)?")


def _decode(raw: bytes) -> str:
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    if raw[:2] in (b"<\x00", b"\x00<"):
        return raw.decode("utf-16-le" if raw[1] == 0 else "utf-16-be")
    return raw.decode("utf-8-sig", errors="replace")


def _cells(text: str) -> list[str]:
    out = []
    for m in _CELL.finditer(text):
        value = html.unescape(_TAG.sub("", m.group(1)))
        value = " ".join(value.split())
        out.append(value)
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


def _numbers(value: str) -> list[float]:
    nums = []
    for m in _NUM.finditer(value):
        token = m.group(0).replace(" ", "").replace(" ", "")
        try:
            nums.append(float(token))
        except ValueError:
            pass
    return nums


def _first(value: str | None) -> float | None:
    if not value:
        return None
    nums = _numbers(value)
    return nums[0] if nums else None


def _percent(value: str | None) -> float | None:
    """'1 234.56 (12.34%)' or '12.34% (1 234.56)' -> 12.34"""
    if not value:
        return None
    m = re.search(r"(-?\d[\d\s ]*(?:\.\d+)?)\s*%", value)
    if not m:
        return None
    return float(m.group(1).replace(" ", "").replace(" ", ""))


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
    text = _decode(Path(path).read_bytes())
    f = _labelled(_cells(text))

    deposit = _first(f.get("initial deposit"))
    net = _first(f.get("total net profit"))
    profit_trades = f.get("profit trades (% of total)")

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
        "win_rate_pct": _percent(profit_trades),
        "history_quality": f.get("history quality"),
    }
    if metrics["total_trades"] is not None:
        metrics["total_trades"] = int(metrics["total_trades"])
    return {k: v for k, v in metrics.items() if v is not None}
