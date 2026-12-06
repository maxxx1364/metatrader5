"""Publish Arena content to a Telegram channel through the Bot API.

Needs two environment variables:
  TELEGRAM_BOT_TOKEN  the token @BotFather gave (the bot must be a channel admin)
  TELEGRAM_CHAT_ID    the channel, e.g. @system_arena, or its numeric id
"""

from __future__ import annotations

import io
import json
import os
from pathlib import Path

import requests

API = "https://api.telegram.org"
CAPTION_LIMIT = 1024  # Telegram's limit for photo/video captions
TEXT_LIMIT = 4096


class TelegramError(RuntimeError):
    pass


def _config() -> tuple[str, str]:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat:
        raise TelegramError(
            "TELEGRAM_BOT_TOKEN و TELEGRAM_CHAT_ID در متغیرهای محیطی تنظیم نشده‌اند.")
    return token, chat


def _call(method: str, data: dict | None = None, files: dict | None = None,
          session=requests) -> dict:
    token, _ = _config()
    resp = session.post(f"{API}/bot{token}/{method}", data=data, files=files, timeout=120)
    try:
        body = resp.json()
    except ValueError:
        raise TelegramError(f"{method}: HTTP {resp.status_code}") from None
    if not body.get("ok"):
        # never echo the URL: it contains the token
        raise TelegramError(f"{method}: {body.get('description', 'unknown error')}")
    return body["result"]


def check(session=requests) -> dict:
    """Bot identity and the channel it posts to, without publishing anything."""
    _, chat = _config()
    me = _call("getMe", session=session)
    info = _call("getChat", {"chat_id": chat}, session=session)
    return {"bot": me.get("username"), "channel": info.get("title"),
            "channel_username": info.get("username")}


def _split_caption(text: str) -> tuple[str, str]:
    """Caption that fits on the media, plus any overflow to send as a text message."""
    if len(text) <= CAPTION_LIMIT:
        return text, ""
    cut = text.rfind("\n", 0, CAPTION_LIMIT)
    cut = cut if cut > CAPTION_LIMIT // 2 else CAPTION_LIMIT
    return text[:cut].rstrip(), text[cut:].lstrip()


def send_text(text: str, session=requests) -> list[dict]:
    _, chat = _config()
    sent = []
    while text:
        part, text = text[:TEXT_LIMIT], text[TEXT_LIMIT:]
        sent.append(_call("sendMessage", {"chat_id": chat, "text": part,
                                          "disable_web_page_preview": "true"}, session=session))
    return sent


def send_photos(paths: list[Path], caption: str = "", session=requests) -> list[dict]:
    """One photo, or an album of up to 10 with the caption on the first."""
    _, chat = _config()
    cap, rest = _split_caption(caption)
    sent = []
    if len(paths) == 1:
        with open(paths[0], "rb") as fh:
            sent.append(_call("sendPhoto", {"chat_id": chat, "caption": cap},
                              {"photo": fh}, session=session))
    else:
        for start in range(0, len(paths), 10):
            batch = paths[start : start + 10]
            media, files = [], {}
            for i, p in enumerate(batch):
                key = f"f{i}"
                item = {"type": "photo", "media": f"attach://{key}"}
                if start == 0 and i == 0 and cap:
                    item["caption"] = cap
                media.append(item)
                files[key] = open(p, "rb")
            try:
                sent.extend(_call("sendMediaGroup", {"chat_id": chat, "media": json.dumps(media)},
                                  files, session=session))
            finally:
                for fh in files.values():
                    fh.close()
    if rest:
        sent.extend(send_text(rest, session=session))
    return sent


def send_video(path: Path, caption: str = "", cover: Path | None = None,
               session=requests) -> list[dict]:
    _, chat = _config()
    cap, rest = _split_caption(caption)
    files = {"video": open(path, "rb")}
    data = {"chat_id": chat, "caption": cap, "supports_streaming": "true"}
    if cover:
        files["thumbnail"] = ("thumb.jpg", _thumbnail(cover), "image/jpeg")
        data["thumbnail"] = "attach://thumbnail"
    try:
        sent = [_call("sendVideo", data, files, session=session)]
    finally:
        files["video"].close()
    if rest:
        sent.extend(send_text(rest, session=session))
    return sent


def _thumbnail(path: Path) -> bytes:
    """Telegram wants a JPEG thumbnail, at most 320px a side and under 200 kB."""
    from PIL import Image

    img = Image.open(path).convert("RGB")
    img.thumbnail((320, 320))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=85)
    return buf.getvalue()


def publish_post_dir(post_dir: Path, session=requests) -> list[dict]:
    """Publish one rendered post folder (from `python -m arena posts`)."""
    post_dir = Path(post_dir)
    cap_file = post_dir / "caption.txt"
    caption = cap_file.read_text(encoding="utf-8").strip() if cap_file.exists() else ""
    videos = sorted(post_dir.glob("*.mp4"))
    if videos:
        cover = post_dir / "cover.png"
        return send_video(videos[0], caption, cover if cover.exists() else None, session=session)
    slides = sorted(post_dir.glob("slide-*.png"))
    if not slides:
        raise TelegramError(f"در {post_dir} تصویر یا ویدئویی برای انتشار نیست.")
    return send_photos(slides, caption, session=session)
