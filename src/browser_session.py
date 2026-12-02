"""
Persistent Chrome Session Manager for Zero-Token Playwright Automation.
Uses a dedicated Chrome user-data-dir so sessions (Indeed, Naukri, LinkedIn,
Cutshort, Instahyre) stay logged in permanently without hitting macOS Chrome 136+
default-directory remote-debugging restrictions.
"""

import random
import shutil
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

DEFAULT_PROFILE_DIR = Path.home() / ".autoapply-chrome-profile"


def get_platform_profile_dir(platform: str) -> Path:
    """
    Return an isolated Chrome user-data-dir per platform (e.g. ~/.autoapply-chrome-profile-indeed)
    so Indeed and Wellfound can run simultaneously in parallel terminals.
    Seeds from DEFAULT_PROFILE_DIR on first run so existing logins carry over.
    """
    target = Path.home() / f".autoapply-chrome-profile-{platform.lower()}"
    if not target.exists() and DEFAULT_PROFILE_DIR.exists():
        try:
            shutil.copytree(
                DEFAULT_PROFILE_DIR,
                target,
                ignore=shutil.ignore_patterns("SingletonLock", "SingletonSocket", "SingletonCookie", "RunningChromeVersion"),
                dirs_exist_ok=True,
            )
            print(f"[*] Initialized isolated Chrome profile for {platform} from saved session: {target}")
        except Exception as exc:
            print(f"[!] Could not seed profile {target} ({exc}); starting fresh profile.")
            target.mkdir(parents=True, exist_ok=True)
    return target


def human_pause(min_ms: int = 650, max_ms: int = 1600) -> None:
    """Sleep for a randomized human-like duration to avoid rigid bot cadences."""
    delay = random.randint(min_ms, max_ms) / 1000.0
    time.sleep(delay)


@contextmanager
def open_browser_context(
    headless: bool = False,
    profile_dir: Optional[Path] = None,
    cdp_url: Optional[str] = None,
    background: bool = False,
) -> Iterator[tuple]:
    """
    Yields (playwright, browser_context).
    Supports persistent Chrome context (default), minimized/off-screen background mode,
    or explicit CDP attachment (--cdp-url).
    """
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        if cdp_url:
            browser = p.chromium.connect_over_cdp(cdp_url, timeout=10_000)
            ctx = browser.contexts[0] if browser.contexts else browser.new_context()
            try:
                yield p, ctx
            finally:
                browser.close()
            return

        user_dir = Path(profile_dir) if profile_dir else DEFAULT_PROFILE_DIR
        user_dir.mkdir(parents=True, exist_ok=True)

        chrome_args = [
            "--disable-blink-features=AutomationControlled",
            "--no-first-run",
            "--no-default-browser-check",
        ]
        if background and not headless:
            chrome_args.extend(["--window-position=-32000,-32000", "--start-minimized"])

        launch_kwargs = dict(
            user_data_dir=str(user_dir),
            headless=headless,
            viewport={"width": 1366, "height": 860},
            args=chrome_args,
            ignore_default_args=["--enable-automation"],
        )

        # Prefer genuine Google Chrome channel when installed on macOS/desktop
        try:
            ctx = p.chromium.launch_persistent_context(channel="chrome", **launch_kwargs)
        except Exception:
            ctx = p.chromium.launch_persistent_context(**launch_kwargs)

        try:
            yield p, ctx
        finally:
            ctx.close()
