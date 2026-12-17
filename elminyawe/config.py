# ============================================================
#  ELMINYAWE Solver - central configuration (v4.0.0)
#  Every value is environment-driven and optional; defaults
#  match the proven v3.x behavior exactly.
# ============================================================
import os


def _env_int(name: str, default: int, lo=None, hi=None) -> int:
    raw = str(os.environ.get(name, "") or "").strip()
    try:
        value = int(raw) if raw else int(default)
    except (TypeError, ValueError):
        value = int(default)
    if lo is not None:
        value = max(lo, value)
    if hi is not None:
        value = min(hi, value)
    return value


def _env_bool(name: str, default: bool) -> bool:
    raw = str(os.environ.get(name, "") or "").strip().lower()
    if raw == "":
        return default
    return raw not in ("0", "false", "no", "off")


VERSION = "4.0.0"
SERVICE_NAME = os.environ.get("ELMINYAWE_NAME", "ELMINYAWE Solver")

# --- network / server -----------------------------------------
HOST = os.environ.get("HOST", "0.0.0.0")
PRIMARY_PORT = _env_int("ELMINYAWE_PORT", 8191, 1, 65535)
LOG_LEVEL = os.environ.get("LOG_LEVEL", "info").upper()

# --- solving engine -------------------------------------------
MAX_CONCURRENT = _env_int("MAX_CONCURRENT_SOLVES", 2, 1, 16)
WORKER_WAIT = _env_int("WORKER_WAIT_TIMEOUT", 5, 1, 300)
SOLVE_ATTEMPTS = _env_int("SOLVE_ATTEMPTS", 10, 1, 60)
#  absolute wall-clock guard: a solve that has not finished by then is
#  reported as an engine error (the worker keeps running and releases
#  its slot when it actually finishes - no leaks).
SOLVE_HARD_LIMIT = _env_int("ELMINYAWE_SOLVE_HARD_LIMIT", 180, 30, 600)

#  Browser pool recycling (v4.0.0): long-lived browsers are reused across
#  solves; a worker relaunches its browser after N solves or M seconds of
#  age (whichever comes first) to keep memory stable in production.
RECYCLE_SOLVES = _env_int("ELMINYAWE_RECYCLE_SOLVES", 40, 1, 10000)
RECYCLE_SECONDS = _env_int("ELMINYAWE_RECYCLE_SECONDS", 900, 30, 86400)

# --- smart inspection ------------------------------------------
PAGE_FETCH_TIMEOUT = _env_int("PAGE_FETCH_TIMEOUT", 15, 1, 120)
#  cache auto-detected sitekeys per URL for this many seconds (0 = off).
#  Safe: sitekeys are static page content; tokens are NEVER cached
#  (Turnstile tokens are single-use - validating/submitting one twice fails).
INSPECT_TTL = _env_int("ELMINYAWE_INSPECT_TTL", 60, 0, 3600)

# --- async tasks -----------------------------------------------
TASK_TTL = _env_int("TASK_TTL_SECONDS", 1800, 10, 86400)
TASK_WAIT = _env_int("TASK_WAIT_TIMEOUT", 120, 1, 3600)

# --- siteverify -------------------------------------------------
SITEVERIFY_TIMEOUT = _env_int("SITEVERIFY_TIMEOUT", 10, 1, 60)

# --- multi-captcha (v4.0.0) --------------------------------------
#  Vosk model directory for the reCAPTCHA v2 audio challenge path.
#  The Docker image bundles it at /app/models/vosk-model-small-en-us-0.15
#  (build with --build-arg INSTALL_AUDIO=false to skip the model).
AUDIO_MODEL_PATH = os.environ.get(
    "VOSK_MODEL_PATH",
    os.environ.get("ELMINYAWE_AUDIO_MODEL", "")
    or "/app/models/vosk-model-small-en-us-0.15",
)
AUDIO_ENABLED = _env_bool("ELMINYAWE_AUDIO", True)
#  task/auto-detection default: "auto" classifies the page, or pin one of
#  turnstile | recaptcha_v2 | recaptcha_v3 | recaptcha_enterprise | hcaptcha
CAPTCHA_TYPES = ("turnstile", "recaptcha_v2", "recaptcha_v3",
                 "recaptcha_enterprise", "hcaptcha", "auto")

# --- clearance mode (experimental, v4.0.0) ----------------------
CLEARANCE_WAIT_DEFAULT = _env_int("ELMINYAWE_CLEARANCE_WAIT", 45, 5, 180)

# --- browser posture --------------------------------------------
ALLOWED_BROWSERS = ("chromium", "chrome", "msedge")
BROWSER_DEFAULT = (os.environ.get("ELMINYAWE_BROWSER", "chromium") or "chromium").strip().lower()
if BROWSER_DEFAULT not in ALLOWED_BROWSERS:
    BROWSER_DEFAULT = "chromium"

#  v3.3.0 stealth posture, unchanged: headed browser on the built-in Xvfb
#  by default with the real browser User-Agent (a mismatched/forced UA is
#  a known detection signal); headless auto-builds a version-matched UA.
HEADLESS_DEFAULT = _env_bool("ELMINYAWE_HEADLESS", False)

ELMINYAWE_UA = os.environ.get("ELMINYAWE_UA", "") or None
CHROMIUM_EXTRA_ARGS = os.environ.get("ELMINYAWE_CHROMIUM_ARGS", "") or ""

#  UA used for plain HTTP fetches (page inspection, siteverify) - not the
#  browser UA, just a normal client header for urllib.
REQUEST_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

#  Reported by /health (populated by launch.py: primary public API port
#  first, platform compat alias second, if any).
LISTENERS_ENV = "ELMINYAWE_LISTENERS"
