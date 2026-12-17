# ============================================================
#  ELMINYAWE Smart Inspection (v4.0.0)
#  Fetch the target page and locate the Turnstile widget + its
#  settings (sitekey / action / cdata / widget attributes).
#  Ported from v3.x with TWO fixes:
#    - FIXED: v3.x crashed on import here
#      (info["widget"].group(1)] was a SyntaxError); the widget
#      attribute loop now writes info["widget"][attr] correctly.
#    - NEW: successful inspections are cached per URL for
#      ELMINYAWE_INSPECT_TTL seconds (sitekeys are static page
#      content). Errors are never cached. Tokens are NEVER cached.
# ============================================================
from __future__ import annotations

import re
import ssl
import threading
import time
import urllib.request
from typing import Optional

from . import config

RE_DATA_SITEKEY = re.compile(
    r"""data-sitekey\s*=\s*["']([0-9A-Za-z_\-]{20,60})["']""", re.I
)
RE_JSON_SITEKEY = re.compile(r""""sitekey"\s*:\s*"([0-9A-Za-z_\-]{20,60})""", re.I)
RE_TURNSTILE_MARK = re.compile(
    r"""challenges\.cloudflare\.com/turnstile|cf-turnstile-response""", re.I
)
RE_ACTION = re.compile(r"""data-action\s*=\s*["']([^"']{1,120})["']""", re.I)
RE_CDATA = re.compile(r"""data-cdata\s*=\s*["']([^"']{1,300})["']""", re.I)
RE_WIDGET_ATTR = re.compile(
    r"""data-(theme|size|appearance|retry|refresh-expired)\s*=\s*["']([^"']{1,40})["']""",
    re.I,
)

MAX_HTML_BYTES = 3_000_000

_CACHE = {}
_CACHE_LOCK = threading.Lock()
_CACHE_MAX = 128


def fetch_page(url: str) -> tuple:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": config.REQUEST_UA,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=config.PAGE_FETCH_TIMEOUT, context=ctx) as resp:
        return int(resp.getcode() or 0), resp.read(MAX_HTML_BYTES).decode("utf-8", "replace")


def inspect_html(html: str) -> dict:
    """Pure parse: locate the Turnstile widget in an HTML string."""
    info = {
        "has_turnstile": False,
        "sitekey": None,
        "sitekey_source": None,
        "widget": {},
    }
    if RE_TURNSTILE_MARK.search(html):
        info["has_turnstile"] = True

    match = RE_DATA_SITEKEY.search(html)
    if match:
        info["sitekey"] = match.group(1)
        info["sitekey_source"] = "auto_detected:data-sitekey"
    else:
        match = RE_JSON_SITEKEY.search(html)
        if match:
            info["sitekey"] = match.group(1)
            info["sitekey_source"] = "auto_detected:embedded"

    for key, rx in (("action", RE_ACTION), ("cdata", RE_CDATA)):
        m = rx.search(html)
        if m:
            info["widget"][key] = m.group(1)
    #  v4.0.0 FIX: v3.x had info["widget"].group(1)] here (SyntaxError).
    for m in RE_WIDGET_ATTR.finditer(html):
        attr = m.group(1).lower()
        if attr not in info["widget"]:
            info["widget"][attr] = m.group(2)
    return info


def inspect_page(url: str) -> dict:
    """Fetch the target page and locate the Turnstile widget + settings
    (cached per URL on success only)."""
    now = time.time()
    if config.INSPECT_TTL > 0:
        with _CACHE_LOCK:
            hit = _CACHE.get(url)
            if hit and now - hit["ts"] <= config.INSPECT_TTL:
                return dict(hit["info"])

    info = {
        "page_fetched": False,
        "has_turnstile": False,
        "sitekey": None,
        "sitekey_source": None,
        "widget": {},
    }
    try:
        code, html = fetch_page(url)
        info["page_fetched"] = True
        info["http_status"] = code
    except Exception as exc:
        info["error"] = f"{type(exc).__name__}: {exc}"
        return info

    parsed = inspect_html(html)
    info.update(parsed)

    if config.INSPECT_TTL > 0:
        with _CACHE_LOCK:
            if len(_CACHE) >= _CACHE_MAX:
                #  drop the oldest entries to keep the cache bounded
                oldest = sorted(_CACHE.items(), key=lambda kv: kv[1]["ts"])[:16]
                for k, _v in oldest:
                    _CACHE.pop(k, None)
            _CACHE[url] = {"ts": now, "info": dict(info)}
    return info
