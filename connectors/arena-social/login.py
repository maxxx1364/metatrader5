"""One-time Instagram login for the Arena social connector.

Run it in a terminal on the computer where the connector will run:

    python connectors/arena-social/login.py

It asks for the username and password, handles two-factor and challenge
codes, and saves only Instagram's session (not the password) to
ARENA_SOCIAL_HOME (default: ~/.arena-social/ig_session.json).
Run it again whenever the connector reports that the session expired.
"""

from __future__ import annotations

import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import make_client, session_path  # noqa: E402

from instagrapi.exceptions import TwoFactorRequired  # noqa: E402


def main() -> int:
    path = session_path()
    username = input("Instagram username: ").strip().lstrip("@")
    password = getpass.getpass("Instagram password (not shown, not saved): ")

    cl = make_client()
    if path.exists():
        # keep the same device identity as before, so Instagram sees a known device
        cl.load_settings(path)
    cl.challenge_code_handler = lambda user, choice: input(
        f"Instagram sent a security code ({choice}). Enter it: ").strip()

    try:
        cl.login(username, password)
    except TwoFactorRequired:
        code = input("Two-factor code (from SMS or authenticator app): ").strip()
        cl.login(username, password, verification_code=code)

    path.parent.mkdir(parents=True, exist_ok=True)
    cl.dump_settings(path)
    try:
        path.chmod(0o600)
    except OSError:
        pass
    info = cl.account_info()
    print(f"\nLogged in as @{info.username}. Session saved to: {path}")
    print("The password was not saved. You can now use the connector in Claude.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
