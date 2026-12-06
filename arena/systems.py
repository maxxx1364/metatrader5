"""Load systems, decide their stage/verdict, score and rank them."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "arena.json"
SYSTEMS_DIR = ROOT / "systems"

STAGE1_CHECKS = {
    "rules_defined": "قوانین ورود، خروج و حد ضرر دقیق تعریف شده",
    "codable": "قابل کدنویسی به‌صورت اکسپرت",
    "no_repaint": "سیگنال بعداً تغییر نمی‌کند (ریپینت ندارد)",
    "reproducible": "اجرای مستقل به همان نتیجه می‌رسد",
}

# order = position in the leaderboard (best first)
# status: (label, short label for the table, colour)
STATUSES = {
    "approved": ("قبول", "قبول", "green"),
    "conditional": ("قبول مشروط", "قبول مشروط", "amber"),
    "forward": ("در حال فوروارد تست", "فوروارد تست", "blue"),
    "stage2": ("مرحله ۲: تست سوددهی", "تست سوددهی", "blue"),
    "stage1": ("مرحله ۱: بررسی سیگنال", "بررسی سیگنال", "gray"),
    "rejected_stage2": ("رد در مرحله ۲", "رد (مرحله ۲)", "red"),
    "rejected_stage1": ("رد در مرحله ۱", "رد (مرحله ۱)", "red"),
}
STATUS_ORDER = list(STATUSES)


def load_config() -> dict:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


@dataclass
class Verdict:
    status: str
    reasons: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def label(self) -> str:
        return STATUSES[self.status][0]

    @property
    def short(self) -> str:
        return STATUSES[self.status][1]

    @property
    def color(self) -> str:
        return STATUSES[self.status][2]

    @property
    def scored(self) -> bool:
        return self.status not in ("stage1", "rejected_stage1")


def _check_backtest(bt: dict, c: dict) -> tuple[list[str], list[str]]:
    """(not enough data yet, performance failures)"""
    short, fails = [], []
    trades = bt.get("total_trades")
    if trades is not None and trades < c["min_trades"]:
        short.append(f"تعداد معاملات {trades} است؛ برای قضاوت حداقل {c['min_trades']} لازم است")
    years = bt.get("years")
    if years is not None and years < c["min_years"]:
        short.append(f"دوره‌ی بک‌تست {years:g} سال است؛ حداقل {c['min_years']} سال لازم است")
    pf = bt.get("profit_factor")
    if pf is not None and pf < c["min_profit_factor"]:
        fails.append(f"پرافیت فاکتور {pf:g} (حداقل {c['min_profit_factor']:g})")
    dd = bt.get("max_drawdown_pct")
    if dd is not None and dd > c["max_drawdown_pct"]:
        fails.append(f"افت سرمایه {dd:g}٪ (حداکثر {c['max_drawdown_pct']:g}٪)")
    return short, fails


def evaluate(system: dict, criteria: dict) -> Verdict:
    s1 = system.get("stage1", {})
    failed = [STAGE1_CHECKS[k] for k in STAGE1_CHECKS if s1.get(k) is False]
    if failed:
        return Verdict("rejected_stage1", reasons=failed)
    if any(s1.get(k) is not True for k in STAGE1_CHECKS):
        return Verdict("stage1")

    tests = system.get("tests", {})
    bt = tests.get("backtest")
    if not bt or bt.get("profit_factor") is None:
        return Verdict("stage2")
    short, fails = _check_backtest(bt, criteria)
    if fails:
        return Verdict("rejected_stage2", reasons=fails)
    if short:
        return Verdict("stage2", warnings=short)

    warnings = []
    oos = tests.get("out_of_sample")
    if not oos or oos.get("profit_factor") is None:
        return Verdict("stage2")
    if oos["profit_factor"] < criteria["oos_min_profit_factor"]:
        return Verdict(
            "rejected_stage2",
            reasons=[f"پرافیت فاکتور داده‌ی کنارگذاشته {oos['profit_factor']:g} "
                     f"(حداقل {criteria['oos_min_profit_factor']:g})"],
        )
    if oos["profit_factor"] < criteria["min_profit_factor"]:
        warnings.append("عملکرد روی داده‌ی کنارگذاشته ضعیف‌تر از بک‌تست است")

    fw = tests.get("forward")
    if not fw or fw.get("weeks", 0) < criteria["forward_min_weeks"]:
        return Verdict("forward", warnings=warnings)
    fw_fails = []
    if (fw.get("profit_factor") or 0) < criteria["forward_min_profit_factor"]:
        fw_fails.append(f"پرافیت فاکتور فوروارد {fw.get('profit_factor')}")
    if (fw.get("max_drawdown_pct") or 0) > criteria["forward_max_drawdown_pct"]:
        fw_fails.append(f"افت سرمایه‌ی فوروارد {fw.get('max_drawdown_pct')}٪")
    if fw_fails:
        return Verdict("rejected_stage2", reasons=fw_fails)

    return Verdict("conditional" if warnings else "approved", warnings=warnings)


def _clamp(x: float) -> float:
    return max(0.0, min(1.0, x))


def score(system: dict, verdict: Verdict) -> float:
    """0-100. The formula is public so anyone can recompute a rank."""
    if verdict.status in ("stage1", "rejected_stage1", "rejected_stage2"):
        return 0.0
    tests = system.get("tests", {})
    bt = tests.get("backtest") or {}
    if bt.get("profit_factor") is None:
        return 0.0

    pf = bt["profit_factor"]
    total = 30 * _clamp(pf - 1.0)
    total += 25 * _clamp(1 - (bt.get("max_drawdown_pct") or 100) / 30)
    total += 15 * _clamp((bt.get("recovery_factor") or 0) / 5)
    total += 10 * _clamp((bt.get("total_trades") or 0) / 300)

    oos = tests.get("out_of_sample") or {}
    if oos.get("profit_factor") and oos["profit_factor"] > 1 and pf > 1:
        total += 10 * _clamp((oos["profit_factor"] - 1) / (pf - 1))

    fw = tests.get("forward") or {}
    fw_pf = fw.get("profit_factor") or 0
    if verdict.status in ("approved", "conditional"):
        total += 10
    elif fw_pf > 1:
        total += 5 * _clamp(fw.get("weeks", 0) / 4)
    return round(total, 1)


@dataclass
class Entry:
    system: dict
    verdict: Verdict
    score: float
    rank: int = 0

    @property
    def id(self) -> str:
        return self.system["id"]


def system_path(system_id: str, base: Path = SYSTEMS_DIR) -> Path:
    return base / system_id / "system.json"


def load_system(system_id: str, base: Path = SYSTEMS_DIR) -> dict:
    return json.loads(system_path(system_id, base).read_text(encoding="utf-8"))


def save_system(system: dict, base: Path = SYSTEMS_DIR) -> Path:
    path = system_path(system["id"], base)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(system, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def load_all(base: Path = SYSTEMS_DIR) -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(base.glob("*/system.json"))]


def rank(systems: list[dict], criteria: dict) -> list[Entry]:
    entries = []
    for s in systems:
        v = evaluate(s, criteria)
        entries.append(Entry(s, v, score(s, v)))
    entries.sort(key=lambda e: (STATUS_ORDER.index(e.verdict.status), -e.score))
    for i, e in enumerate(entries, 1):
        e.rank = i
    return entries
