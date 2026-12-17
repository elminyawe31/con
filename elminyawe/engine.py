# ============================================================
#  ELMINYAWE Engine - Turnstile solving core (v4.0.0)
#  Technique (the well-known local-widget recipe): a stealth
#  browser loads a local page that embeds the Turnstile widget
#  for the target sitekey, then a checkbox click loop polls for
#  the token. v4.0.0 keeps the pooled-browser structure so the
#  same browser is reused across solves instead of being
#  relaunched per request.
#  Hardening kept from the reference recipe:
#    - Docker-safe Chromium launch flags (--no-sandbox,
#      --disable-dev-shm-usage)
#    - browser channel support: chromium / chrome / msedge
#    - per-solve proxy support (parsed into patchright format)
#    - configurable attempts / user-agent / headless
#  v3.3.0 stealth posture (unchanged):
#    - no forced UA by default: headed mode uses the real browser
#      UA; headless mode auto-builds a UA matching the real browser
#      version (navigator.userAgent stays consistent)
#    - GPU stack untouched (no --disable-gpu) so WebGL/WebGPU
#      fingerprints stay identical to a real browser
#    - v4.0.0: the UA (when explicitly provided) is applied at the
#      CONTEXT level instead of a launch flag - cleaner and equal
#      in both modes; default posture is untouched.
# ============================================================
from __future__ import annotations

import os
import shlex
import time
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urlsplit

from patchright.sync_api import sync_playwright

from . import config

#  Fallback UA used ONLY to derive a major version for the headless
#  auto-UA when the browser binary cannot be queried.
FALLBACK_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36"
)
UA_TEMPLATE = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/{major}.0.0.0 Safari/537.36"
)

# Flags that keep Chromium stable inside containers.
#  --disable-gpu / --disable-software-rasterizer are deliberately ABSENT
#  (killing the GPU stack degrades WebGL/WebGPU fingerprints).
DOCKER_ARGS = [
    "--no-sandbox",
    "--disable-dev-shm-usage",
    "--no-first-run",
    "--no-default-browser-check",
    "--window-size=1280,720",
]

# Browser channel per browser_type (chromium = full build with the new
# headless mode; chrome/msedge = system-installed browsers when present)
CHANNELS = {
    "chromium": "chromium",
    "chrome": "chrome",
    "msedge": "msedge",
}


def parse_proxy(proxy: Optional[str]) -> Optional[dict]:
    """
    Accepts:  host:port | scheme://host:port | scheme://user:pass@host:port
    Returns:  patchright proxy dict, or None when empty/invalid.
    """
    if not proxy or not str(proxy).strip():
        return None
    raw = str(proxy).strip()
    if "://" not in raw:
        raw = "http://" + raw
    try:
        parts = urlsplit(raw)
        if not parts.hostname:
            return None
        default_port = 443 if parts.scheme == "https" else 80
        server = f"{parts.scheme or 'http'}://{parts.hostname}:{parts.port or default_port}"
        out = {"server": server}
        if parts.username:
            out["username"] = parts.username
        if parts.password:
            out["password"] = parts.password
        return out
    except Exception:
        return None


def build_launch_args() -> list:
    """Docker-safe Chromium args + operator-provided extras."""
    args = list(DOCKER_ARGS)
    extra = (config.CHROMIUM_EXTRA_ARGS or "").strip()
    if extra:
        args.extend(shlex.split(extra))
    return args


@dataclass
class CaptchaResult:
    """Generic result for recaptcha / hcaptcha flows."""
    token: Optional[str]
    elapsed_time_seconds: float
    status: str                    # success | failure | error | busy
    reason: Optional[str] = None
    provider: str = "generic"
    info: dict = field(default_factory=dict)


@dataclass
class TurnstileResult:
    turnstile_value: Optional[str]
    elapsed_time_seconds: float
    status: str                    # success | failure | error | busy | cancelled
    reason: Optional[str] = None


HTML_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>ELMINYAWE</title>
    <script src="https://challenges.cloudflare.com/turnstile/v0/api.js" async></script>
    <script>
        async function fetchIP() {
            try {
                const response = await fetch('https://api64.ipify.org?format=json');
                const data = await response.json();
                document.getElementById('ip-display').innerText = `Your IP: ${data.ip}`;
            } catch (error) {
                console.error('Error fetching IP:', error);
                document.getElementById('ip-display').innerText = 'Failed to fetch IP';
            }
        }
        window.onload = fetchIP;
    </script>
</head>
<body>
    <!-- cf turnstile -->
    <p id="ip-display">Fetching your IP...</p>
</body>
</html>
"""


def auto_ua(browser) -> str:
    """Headless + no explicit UA -> UA built from the REAL browser major
    version so navigator.userAgent and the binary always agree."""
    major = ""
    try:
        major = str(browser.version or "").split(".")[0]
    except Exception:
        pass
    if not major or not major.isdigit():
        major = FALLBACK_UA.split("Chrome/")[1].split(".")[0]
    return UA_TEMPLATE.format(major=major)


def launch_browser(channel: str, headless: bool):
    """Start patchright + launch the browser. Returns (playwright, browser).
    Caller MUST eventually call close_browser() (safe on partial values)."""
    pw = sync_playwright().start()
    try:
        browser = pw.chromium.launch(
            channel=CHANNELS.get(channel, "chromium"),
            headless=headless,
            args=build_launch_args(),
        )
    except Exception:
        try:
            pw.stop()
        except Exception:
            pass
        raise
    return pw, browser


def close_browser(pw, browser) -> None:
    for obj, meth in ((browser, "close"), (pw, "stop")):
        if obj is not None:
            try:
                getattr(obj, meth)()
            except Exception:
                pass


def open_context(browser, headless: bool, useragent: Optional[str] = None,
                 proxy: Optional[str] = None):
    """New browser context with the v3.3.0 UA policy. Returns (context, ua)."""
    context_kwargs = {"proxy": parse_proxy(proxy)}
    ua = useragent or config.ELMINYAWE_UA or None
    if not ua and headless:
        ua = auto_ua(browser)
    if ua:
        context_kwargs["user_agent"] = ua
    return browser.new_context(**context_kwargs), ua


def solve_with(browser, url: str, sitekey: str, action: Optional[str] = None,
               cdata: Optional[str] = None, proxy: Optional[str] = None,
               headless: bool = True, useragent: Optional[str] = None,
               attempts: Optional[int] = None,
               channel: Optional[str] = None) -> TurnstileResult:
    """Run one Turnstile solve on an ALREADY-LAUNCHED browser (pooled).
    `channel` is accepted for signature symmetry; the pool guarantees the
    browser was launched with the requested channel."""
    del channel  # informational only
    start_time = time.time()
    effective_attempts = max(1, int(attempts or config.SOLVE_ATTEMPTS))
    context = None
    try:
        context, _ua = open_context(browser, headless, useragent, proxy)
        page = context.new_page()

        url_with_slash = url + "/" if not url.endswith("/") else url

        turnstile_div = (
            '<div class="cf-turnstile" style="background: white;" '
            f'data-sitekey="{sitekey}"'
            + (f' data-action="{action}"' if action else "")
            + (f' data-cdata="{cdata}"' if cdata else "")
            + "></div>"
        )
        page_data = HTML_TEMPLATE.replace("<!-- cf turnstile -->", turnstile_div)

        page.route(url_with_slash, lambda route: route.fulfill(body=page_data, status=200))
        page.goto(url_with_slash)

        # shrink the widget so the checkbox sits at a natural click position
        try:
            page.eval_on_selector(
                "//div[@class='cf-turnstile']", "el => el.style.width = '70px'"
            )
        except Exception:
            pass

        turnstile_value = None
        for _ in range(effective_attempts):
            try:
                check = page.input_value("[name=cf-turnstile-response]", timeout=2000)
                if check == "":
                    try:
                        page.locator("//div[@class='cf-turnstile']").click(timeout=1000)
                    except Exception:
                        pass
                    time.sleep(0.5)
                else:
                    turnstile_value = check
                    break
            except Exception:
                pass

        elapsed = round(time.time() - start_time, 3)
        if turnstile_value:
            return TurnstileResult(
                turnstile_value=turnstile_value,
                elapsed_time_seconds=elapsed,
                status="success",
            )
        return TurnstileResult(
            turnstile_value=None,
            elapsed_time_seconds=elapsed,
            status="failure",
            reason="Max attempts reached without token retrieval",
        )
    except Exception as exc:
        elapsed = round(time.time() - start_time, 3)
        return TurnstileResult(
            turnstile_value=None,
            elapsed_time_seconds=elapsed,
            status="error",
            reason=f"{type(exc).__name__}: {exc}",
        )
    finally:
        if context is not None:
            try:
                context.close()
            except Exception:
                pass


class TurnstileSolver:
    """Standalone one-shot solver (a fresh browser per solve).

    The API uses the pooled engine instead; this class is kept for
    drop-in compatibility with v3.x embedders and for tests."""

    def __init__(self, headless: bool = True, useragent: Optional[str] = None,
                 browser_type: str = "chromium", attempts: Optional[int] = None):
        self.headless = bool(headless)
        self.useragent = useragent or config.ELMINYAWE_UA or None
        self.browser_type = browser_type
        self.attempts = max(1, int(attempts or config.SOLVE_ATTEMPTS))

    def solve(self, url: str, sitekey: str, action: Optional[str] = None,
              cdata: Optional[str] = None, proxy: Optional[str] = None) -> TurnstileResult:
        pw = browser = None
        try:
            pw, browser = launch_browser(self.browser_type, self.headless)
            return solve_with(
                browser, url=url, sitekey=sitekey, action=action, cdata=cdata,
                proxy=proxy, headless=self.headless, useragent=self.useragent,
                attempts=self.attempts, channel=self.browser_type,
            )
        except Exception as exc:
            return TurnstileResult(
                turnstile_value=None,
                elapsed_time_seconds=0.0,
                status="error",
                reason=f"{type(exc).__name__}: {exc}",
            )
        finally:
            close_browser(pw, browser)
