"""Shared helpers for the Arena social connector."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path


def home() -> Path:
    return Path(os.environ.get("ARENA_SOCIAL_HOME", Path.home() / ".arena-social"))


def session_path() -> Path:
    return home() / "ig_session.json"


def state_path() -> Path:
    return home() / "publish_log.json"


def make_client():
    from instagrapi import Client

    cl = Client()
    # human-like pauses between the private-API requests of one action
    cl.delay_range = [2, 6]
    cl.set_locale("fa_IR")
    cl.set_country("IR")
    cl.set_country_code(98)
    cl.set_timezone_offset(int(3.5 * 3600))
    proxy = os.environ.get("ARENA_IG_PROXY", "").strip()
    if proxy:
        cl.set_proxy(proxy)
    return cl


class PublishLog:
    """Remembers what was published where, and enforces the posting pace."""

    def __init__(self, path: Path | None = None):
        self.path = path or state_path()
        self.data = {"posts": {}, "instagram_times": []}
        if self.path.exists():
            self.data.update(json.loads(self.path.read_text(encoding="utf-8")))

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")

    def published(self, post_id: str, platform: str) -> dict | None:
        return self.data["posts"].get(post_id, {}).get(platform)

    def record(self, post_id: str, platform: str, ref: str, now: float | None = None) -> None:
        now = time.time() if now is None else now
        self.data["posts"].setdefault(post_id, {})[platform] = {"ref": ref, "at": int(now)}
        if platform == "instagram":
            self.data["instagram_times"].append(int(now))
        self.save()

    def instagram_wait(self, max_per_day: int, min_gap_min: int, now: float | None = None) -> int:
        """Seconds until another Instagram post is allowed (0 = allowed now)."""
        now = time.time() if now is None else now
        times = [t for t in self.data["instagram_times"] if now - t < 86400]
        self.data["instagram_times"] = times
        waits = []
        if times and now - times[-1] < min_gap_min * 60:
            waits.append(int(times[-1] + min_gap_min * 60 - now))
        if len(times) >= max_per_day:
            waits.append(int(times[-max_per_day] + 86400 - now))
        return max(waits, default=0)
