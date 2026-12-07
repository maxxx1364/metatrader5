"""One-time Instagram login for the Arena social connector.

Run it in a terminal on the computer where the connector will run:

    python connectors/arena-social/login.py

Two ways to log in:
  1. username + password (+ two-factor or security code if Instagram asks)
  2. the `sessionid` cookie of a browser where you are already logged in
     to instagram.com; this skips Instagram's login endpoint entirely

Only Instagram's session is saved, to ARENA_SOCIAL_HOME
(default: ~/.arena-social/ig_session.json). The password is never saved.
"""

from __future__ import annotations

import getpass
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import home, make_client, session_path  # noqa: E402

from instagrapi import exceptions as ex  # noqa: E402

USERNAME = re.compile(r"^[a-z0-9._]{1,30}$")
LOCK_MINUTES = 60  # after a failed attempt, no new attempt for this long


def _lock_path() -> Path:
    return home() / "login_lock.json"


def locked_for(now: float | None = None) -> int:
    """Seconds left before another login attempt is allowed (0 = allowed)."""
    now = time.time() if now is None else now
    try:
        last = json.loads(_lock_path().read_text(encoding="utf-8"))["failed_at"]
    except (OSError, ValueError, KeyError):
        return 0
    return max(0, int(last + LOCK_MINUTES * 60 - now))


def record_failure(now: float | None = None) -> None:
    now = time.time() if now is None else now
    _lock_path().parent.mkdir(parents=True, exist_ok=True)
    _lock_path().write_text(json.dumps({"failed_at": int(now)}), encoding="utf-8")


def clear_failure() -> None:
    try:
        _lock_path().unlink()
    except OSError:
        pass

HELP_BLOCKED = """
اینستاگرام ورود با پسورد از این برنامه را فعلاً قبول نکرد.
  • حداقل ۱ ساعت صبر کنید؛ تلاش پشت سر هم، محدودیت را طولانی‌تر می‌کند.
  • اپ اینستاگرام را روی گوشی باز کنید؛ اگر پیام «این شما بودید؟» هست، تأیید کنید.
  • بعد روش ۲ (sessionid مرورگر) را امتحان کنید؛ این روش از صفحه‌ی ورود اینستاگرام رد نمی‌شود.
"""


def ask_username() -> str:
    while True:
        u = input("Instagram username: ").strip().lstrip("@").lower()
        if "-" in u:
            print("  ⚠ یوزرنیم اینستاگرام نمی‌تواند خط تیره (-) داشته باشد. منظورتان "
                  f"«{u.replace('-', '_')}» است؟")
            continue
        if USERNAME.match(u):
            return u
        print("  ⚠ یوزرنیم فقط حروف انگلیسی کوچک، عدد، نقطه و زیرخط دارد.")


def login_password(cl) -> None:
    username = ask_username()
    password = getpass.getpass("Instagram password (not shown, not saved): ")
    cl.challenge_code_handler = lambda user, choice: input(
        f"Instagram sent a security code ({choice}). Enter it: ").strip()
    try:
        cl.login(username, password)
    except ex.TwoFactorRequired:
        code = input("Two-factor code (from SMS or authenticator app): ").strip()
        cl.login(username, password, verification_code=code)


def login_sessionid(cl) -> None:
    print("""
روش sessionid:
  1. در مرورگر کامپیوتر (Chrome یا Edge) وارد instagram.com شوید، با همین پیج.
  2. کلید F12 را بزنید ← تب Application ← Cookies ← https://www.instagram.com
  3. ردیف «sessionid» را پیدا کنید و مقدار ستون Value را کپی کنید.
  این مقدار مثل رمز عبور است: به هیچ‌کس ندهید و جایی نفرستید.
""")
    sid = getpass.getpass("sessionid (not shown): ").strip().strip('"')
    if not sid:
        raise SystemExit("sessionid خالی است.")
    cl.login_by_sessionid(sid)


def main() -> int:
    wait = locked_for()
    if wait:
        print(f"⏳ تلاش قبلی ناموفق بود. برای این‌که اینستاگرام ما را ربات تشخیص ندهد، "
              f"تا {wait // 60 + 1} دقیقه‌ی دیگر دوباره امتحان نکنید.")
        return 1
    rc = _attempt()
    if rc:
        record_failure()
    else:
        clear_failure()
    return rc


def _attempt() -> int:
    path = session_path()
    print("روش ورود:\n  1) یوزرنیم و پسورد\n  2) sessionid مرورگر (اگر روش ۱ خطا داد)")
    choice = input("انتخاب (1 یا 2): ").strip()

    cl = make_client()
    if path.exists():
        # keep the same device identity as before, so Instagram sees a known device
        cl.load_settings(path)

    try:
        if choice == "2":
            login_sessionid(cl)
        else:
            login_password(cl)
        info = cl.account_info()
    except ex.BadPassword:
        print("\n❌ پسورد اشتباه است (یا اینستاگرام به این ورود مشکوک است).")
        return 1
    except ex.UserNotFound:
        print("\n❌ این یوزرنیم پیدا نشد. املای آن را دوباره بررسی کنید.")
        return 1
    except (ex.ClientNeedsUpgradeError, ex.PleaseWaitFewMinutes, ex.RateLimitError) as e:
        print(f"\n❌ {type(e).__name__}")
        print(HELP_BLOCKED)
        return 1
    except (ex.ChallengeRequired, ex.CaptchaChallengeRequired, ex.ChallengeError) as e:
        print(f"\n❌ اینستاگرام تأیید امنیتی خواست ({type(e).__name__}).")
        print("اپ اینستاگرام را روی گوشی باز کنید، تأیید کنید، و کمی بعد دوباره امتحان کنید.")
        return 1
    except ex.LoginRequired:
        print("\n❌ این sessionid معتبر نیست یا منقضی شده. دوباره از مرورگر کپی کنید.")
        return 1
    except Exception as e:  # any other refusal still counts as one attempt
        print(f"\n❌ ورود انجام نشد ({type(e).__name__}).")
        return 1

    path.parent.mkdir(parents=True, exist_ok=True)
    cl.dump_settings(path)
    try:
        path.chmod(0o600)
    except OSError:
        pass
    print(f"\n✅ وارد شدید: @{info.username}. نشست ذخیره شد در: {path}")
    print("پسورد ذخیره نشد. حالا می‌توانید از کانکتور در Claude استفاده کنید.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
