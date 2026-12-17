#!/usr/bin/env bash
# ============================================================
#  ELMINYAWE Solver - container entrypoint (v4.0.0)
#  Single process: the ELMINYAWE API. The pooled browsers run
#  inside it (worker threads, private pipe, no port).
#  Port architecture unchanged: the API is the single public
#  entry on ELMINYAWE_PORT (8191); a platform-injected PORT
#  (e.g. Railway 8080) is bound by the SAME process as an alias.
#  Headed stealth mode by default (Xvfb :99); headless stays
#  available via ELMINYAWE_HEADLESS=true.
# ============================================================
set -e
cd "$(dirname "$0")"
export PYTHONPATH="$(pwd)"
export PYTHONUNBUFFERED=1

HOST="${HOST:-0.0.0.0}"
ELMINYAWE_PORT="${ELMINYAWE_PORT:-8191}"
export ELMINYAWE_PORT

echo "[ELMINYAWE] Solver v4.0.0 - starting"

#  headed stealth mode (default): serve the browser a virtual display
if [ "${ELMINYAWE_HEADLESS:-false}" = "false" ] && [ -z "${DISPLAY:-}" ]; then
  if command -v Xvfb >/dev/null 2>&1; then
    Xvfb :99 -screen 0 1280x720x24 -ac -nolisten tcp >/dev/null 2>&1 &
    export DISPLAY=:99
    #  wait until the display socket is actually ready (up to ~5s)
    for _ in $(seq 1 20); do
      [ -S /tmp/.X11-unix/X99 ] && break
      sleep 0.25
    done
    echo "[ELMINYAWE] virtual display ready on :99 (headed stealth mode)"
  else
    echo "[ELMINYAWE] WARNING: Xvfb not found, staying headless"
  fi
fi

# preflight: engine driver + browser availability (non-fatal warnings)
python - <<'PY'
import glob, os
try:
    import patchright  # noqa: F401
    print("[ELMINYAWE] engine driver: ready")
except Exception as exc:
    print(f"[ELMINYAWE] WARNING: engine driver import failed: {exc}")
cache = os.path.expanduser("~/.cache/ms-playwright")
hits = sorted(glob.glob(os.path.join(cache, "chromium-*")))
chrome = bool(glob.glob(os.path.join(cache, "chrome-*"))) or os.path.exists("/opt/google/chrome/chrome")
if hits:
    detail = os.path.basename(hits[-1]) + (" + chrome channel" if chrome else "")
    print(f"[ELMINYAWE] browser: ready -> {detail}")
else:
    print("[ELMINYAWE] WARNING: chromium not found in patchright cache")
PY

exec python launch.py
