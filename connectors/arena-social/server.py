"""Arena social connector: a local MCP server for Instagram and Telegram.

Runs on the page owner's own computer (Claude Desktop starts it over stdio),
so Instagram sees logins from the device and network it already knows.
The Instagram password is never stored; login.py saves a session once.
"""

from __future__ import annotations

import functools
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(REPO))

from common import PublishLog, make_client, session_path  # noqa: E402

from mcp.server.mcpserver import MCPServer  # noqa: E402

CONTENT = Path(os.environ.get("ARENA_CONTENT_DIR", REPO / "output" / "posts"))
MAX_PER_DAY = int(os.environ.get("ARENA_IG_MAX_PER_DAY", "3"))
MIN_GAP_MIN = int(os.environ.get("ARENA_IG_MIN_GAP_MINUTES", "60"))

mcp = MCPServer(
    "arena-social",
    instructions=(
        "Publishes rendered Arena posts (folders under the content directory, made by "
        "`python -m arena posts`) to Instagram and Telegram. Use list_posts to see what is "
        "ready, then publish by post id. Instagram posting is rate limited on purpose; "
        "never try to work around a wait. If any Instagram call fails, do not retry it "
        "or try a different tool for the same action: report the error to the user and stop, "
        "because repeated attempts are what makes Instagram flag the account as a bot."
    ),
)

_client = None


class ConnectorError(Exception):
    pass


def _ig():
    """The logged-in Instagram client, from the saved session only."""
    global _client
    if _client is not None:
        return _client
    path = session_path()
    if not path.exists():
        raise ConnectorError(
            "هنوز وارد اینستاگرام نشده‌اید. یک بار در ترمینال اجرا کنید: "
            "python connectors/arena-social/login.py")
    cl = make_client()
    cl.load_settings(path)
    _client = cl
    return cl


def _ig_call(fn, *args, **kwargs):
    from instagrapi import exceptions as ex

    global _client
    try:
        result = fn(*args, **kwargs)
    except (ex.LoginRequired, ex.ChallengeRequired, ex.ReloginAttemptExceeded):
        _client = None
        raise ConnectorError(
            "نشست اینستاگرام منقضی شده یا اینستاگرام تأیید امنیتی خواسته است. "
            "اپ اینستاگرام را روی گوشی باز کنید، اگر هشداری هست تأیید کنید، "
            "و بعد دوباره login.py را اجرا کنید.") from None
    except (ex.PleaseWaitFewMinutes, ex.FeedbackRequired) as e:
        raise ConnectorError(
            f"اینستاگرام موقتاً فعالیت را محدود کرده ({type(e).__name__}). "
            "حداقل چند ساعت هیچ پستی منتشر نکنید.") from None
    # keep the refreshed cookies so the next run looks like the same device
    _client.dump_settings(session_path())
    return result


def _post_dir(post_id: str) -> Path:
    if not post_id or "/" in post_id or "\\" in post_id or post_id.startswith("."):
        raise ConnectorError(f"شناسه‌ی پست نامعتبر: {post_id}")
    d = CONTENT / post_id
    if not d.is_dir():
        raise ConnectorError(f"پست {post_id} در {CONTENT} پیدا نشد. اول `python -m arena posts` را اجرا کنید.")
    return d


def _caption(d: Path) -> str:
    f = d / "caption.txt"
    return f.read_text(encoding="utf-8").strip() if f.exists() else ""


def _to_jpeg(paths: list[Path], tmp: Path) -> list[Path]:
    from PIL import Image

    out = []
    for p in paths:
        q = tmp / (p.stem + ".jpg")
        Image.open(p).convert("RGB").save(q, "JPEG", quality=95)
        out.append(q)
    return out


def _kind(d: Path) -> str:
    return "reel" if list(d.glob("*.mp4")) else "carousel"


def _guard(f):
    @functools.wraps(f)
    def wrapped(*args, **kwargs):
        try:
            return f(*args, **kwargs)
        except ConnectorError as e:
            return f"❌ {e}"

    return wrapped


@mcp.tool()
@_guard
def instagram_status() -> str:
    """Check the Instagram login and show the account and the posting allowance."""
    cl = _ig()
    info = _ig_call(cl.account_info)
    wait = PublishLog().instagram_wait(MAX_PER_DAY, MIN_GAP_MIN)
    pace = "می‌توانید الان پست بگذارید" if wait == 0 else f"پست بعدی تا {wait // 60} دقیقه‌ی دیگر مجاز است"
    return f"وارد شده: @{info.username} ({info.full_name}). {pace}. سقف: {MAX_PER_DAY} پست در ۲۴ ساعت."


@mcp.tool()
@_guard
def list_posts() -> str:
    """List rendered Arena posts ready to publish, with where each one was already published."""
    if not CONTENT.is_dir():
        raise ConnectorError(f"پوشه‌ی محتوا پیدا نشد: {CONTENT}")
    log = PublishLog()
    rows = []
    for d in sorted(p for p in CONTENT.iterdir() if p.is_dir()):
        done = [k for k in ("instagram", "telegram") if log.published(d.name, k)]
        first = _caption(d).splitlines()[0] if _caption(d) else ""
        rows.append(f"- {d.name} [{_kind(d)}] منتشرشده در: {', '.join(done) or 'هیچ‌جا'} — {first[:60]}")
    return "\n".join(rows) or "هیچ پستی آماده نیست."


@mcp.tool()
@_guard
def publish_instagram(post_id: str) -> str:
    """Publish one rendered post folder to Instagram (reel, album or single photo), once."""
    d = _post_dir(post_id)
    log = PublishLog()
    if log.published(post_id, "instagram"):
        return f"پست {post_id} قبلاً در اینستاگرام منتشر شده؛ دوباره منتشر نمی‌شود."
    wait = log.instagram_wait(MAX_PER_DAY, MIN_GAP_MIN)
    if wait:
        return f"⏳ برای امنیت پیج، پست بعدی تا {wait // 60} دقیقه‌ی دیگر مجاز نیست."

    cl = _ig()
    caption = _caption(d)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        videos = sorted(d.glob("*.mp4"))
        if videos:
            cover = d / "cover.png"
            thumb = _to_jpeg([cover], tmp)[0] if cover.exists() else None
            media = _ig_call(cl.clip_upload, videos[0], caption, thumbnail=thumb)
        else:
            slides = sorted(d.glob("slide-*.png"))
            if not slides:
                raise ConnectorError(f"در {post_id} تصویری برای انتشار نیست.")
            jpgs = _to_jpeg(slides[:10], tmp)
            if len(jpgs) == 1:
                media = _ig_call(cl.photo_upload, jpgs[0], caption)
            else:
                media = _ig_call(cl.album_upload, jpgs, caption)
    log.record(post_id, "instagram", media.code)
    return f"✅ منتشر شد: https://www.instagram.com/p/{media.code}/"


@mcp.tool()
@_guard
def publish_telegram(post_id: str) -> str:
    """Publish one rendered post folder to the Arena Telegram channel, once."""
    from arena import telegram as tg

    d = _post_dir(post_id)
    log = PublishLog()
    if log.published(post_id, "telegram"):
        return f"پست {post_id} قبلاً در تلگرام منتشر شده؛ دوباره منتشر نمی‌شود."
    try:
        sent = tg.publish_post_dir(d)
    except tg.TelegramError as e:
        raise ConnectorError(f"تلگرام: {e}") from None
    ref = str(sent[0].get("message_id", "")) if sent and isinstance(sent[0], dict) else ""
    log.record(post_id, "telegram", ref)
    return f"✅ در تلگرام منتشر شد ({post_id})."


if __name__ == "__main__":
    mcp.run("stdio")
