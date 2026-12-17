# syntax=docker/dockerfile:1
# ============================================================================
#  ELMINYAWE Solver  v4.0.0  —  Single-Container Edition
# ----------------------------------------------------------------------------
#  Cloudflare Turnstile + Google reCAPTCHA (v2/v3/Enterprise) + hCaptcha
#  solving behind the ELMINYAWE API - all solved locally by a pooled
#  stealth browser, no third-party solving services.
#  Engine: local-widget recipe (stealth patchright browser + widget page
#          + click loop), packaged as elminyawe/ with a POOLED browser
#          engine (v4.0.0): long-lived Chromium instances reused across
#          solves, auto-recycled for memory stability.
#  reCAPTCHA v2 audio path: ffmpeg + Vosk model bundled (INSTALL_AUDIO,
#  best-effort: a failed download never breaks the build - the v2 flow
#  then still auto-passes easy checkboxes and reports audio as unavailable).
#
#  ONE image, ONE container. All application code is COPYied from the
#  repo (reviewable, diffable - no heredocs anymore).
#
#  PORTS ARCHITECTURE (unchanged):
#    - The API gateway is the ONLY public listener: port 8191 (ELMINYAWE_PORT).
#    - The solving workers are fully internal (worker threads + Chromium over
#      a private pipe, no TCP port) on the internal Xvfb display :99.
#    - Platform port compatibility: if the host platform (e.g. Railway)
#      injects its own PORT (say 8080), the SAME API also binds that port.
#      One process, one app, two sockets -> a port-mismatch 502 is
#      impossible by construction.
#
#  STEALTH POSTURE (unchanged, mirrors the proven reference Docker recipe):
#    - headed browser on a virtual display (Xvfb) by default - not headless
#    - real browser User-Agent by default (no forced/mismatched UA)
#    - GPU stack untouched (no --disable-gpu) so WebGL fingerprints stay real
#    - auto User-Agent (matched to the real browser version) only in headless
#
#  BUILD : docker build -t elminyawe-solver .
#          (faster, chromium-only: docker build --build-arg INSTALL_CHROME=false -t elminyawe-solver .)
#  RUN   : docker run -d -p 8191:8191 --shm-size=256m elminyawe-solver
#
#  RAILWAY: one service only. Target Port = 8191 (or leave 8080 — both
#  work, see PORTS ARCHITECTURE above). Delete duplicate services.
#
#  QUICK USE :
#    POST /v1     {"url": "https://site.com/page", "sitekey": "0x4AAA..."}
#    POST /v1     {"url": "...", "type": "auto"}           # any provider
#    POST /v1     {"url": "...", "type": "recaptcha_v3"}
#    GET  /solve  /solve?url=https://site.com/page&sitekey=0x4AAA...
#    GET  /recaptcha/v2?url=...&sitekey=...   /recaptcha/v3   /recaptcha/enterprise
#    GET  /hcaptcha/solve?url=...&sitekey=...
#    GET  /detect?url=...                     # classify the page, no solving
#    GET  /health
#  'sitekey' is optional: if omitted, the API fetches the target page and
#  tries to auto-detect the Turnstile widget settings (sitekey/action/cdata).
#  'secret' is optional: when given, the API validates the token through
#  Cloudflare siteverify and returns the verdict inline (result.siteverify).
#  Standalone validation:  GET/POST /siteverify  (token + secret).
#  'browser' is optional: chromium (default) | chrome | msedge.
#  SMART DIAGNOSTICS: GET /diagnose checks the engine and the network path
#  to Cloudflare's challenge infrastructure (IPv4 + IPv6) and can run a live
#  engine self-test (/diagnose?selftest=true). Failed solves carry targeted
#  'hints' explaining the most likely environmental cause.
#  ASYNC FLOW (task_id + /result polling, richer envelope):
#    POST /task {url, sitekey?, ...}      -> 202 {"task_id": ...}
#    GET  /result?task_id=...             -> poll until the token is ready
#    GET  /tasks                          -> tracked tasks overview
#  NEW IN v4.0.0:
#    multi-captcha: /detect, /solve?type=auto, /recaptcha/v2 (audio path),
#    /recaptcha/v3, /recaptcha/enterprise, /hcaptcha/solve, provider-aware
#    /siteverify; async /task accepts "type" too.
#  EXPERIMENTAL (since v3.x):
#    GET/POST /clearance {url, wait?, proxy?, ...}
#      -> navigates the REAL page, returns cookies incl. cf_clearance + UA
#
#  ENV CONFIG (all optional):
#    ELMINYAWE_PORT=8191       primary public API port (the single entry)
#    PORT=<platform port>      platform-injected compat port
#    HOST=0.0.0.0              bind address
#    LOG_LEVEL=info            info | debug | warning | error
#    MAX_CONCURRENT_SOLVES=2   pooled browser workers (RAM guard)
#    WORKER_WAIT_TIMEOUT=5     seconds a request waits for a free slot (503)
#    SOLVE_ATTEMPTS=10         widget polling attempts per solve (~2.5s each)
#    ELMINYAWE_SOLVE_HARD_LIMIT=180  absolute per-solve wall-clock guard (s)
#    ELMINYAWE_RECYCLE_SOLVES=40     relaunch a pooled browser after N solves
#    ELMINYAWE_RECYCLE_SECONDS=900   ...or after this many seconds of age
#    ELMINYAWE_INSPECT_TTL=60  cache auto-detected sitekeys per URL (s, 0=off)
#    ELMINYAWE_CLEARANCE_WAIT=45    default wait for /clearance (s)
#    ELMINYAWE_AUDIO=true     reCAPTCHA v2 audio path (needs model, bundled)
#    VOSK_MODEL_PATH=/app/models/vosk-model-small-en-us-0.15
#    ELMINYAWE_UA=<chrome ua>  force a User-Agent (optional; real UA default)
#    ELMINYAWE_HEADLESS=false  false = headed on the built-in Xvfb (default)
#    PAGE_FETCH_TIMEOUT=15     seconds for the sitekey auto-detection fetch
#    TASK_TTL_SECONDS=1800     how long finished async tasks are kept
#    TASK_WAIT_TIMEOUT=120     seconds an async task may wait for a free slot
#    ELMINYAWE_BROWSER=chromium  default browser channel (chromium|chrome|msedge)
#    ELMINYAWE_CHROMIUM_ARGS="" extra Chromium launch flags (space-split)
# ============================================================================

FROM python:3.11-slim

#  chrome = real Google Chrome channel. Set INSTALL_CHROME=false for a
#  faster/smaller chromium-only image (the default channel stays chromium).
ARG INSTALL_CHROME=true
#  audio = reCAPTCHA v2 audio challenge path (ffmpeg + Vosk STT model,
#  ~50MB). Set INSTALL_AUDIO=false for a smaller image without it; the
#  v2 flow then still auto-passes easy checkboxes but cannot do audio.
ARG INSTALL_AUDIO=true

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DEBIAN_FRONTEND=noninteractive \
    HOST=0.0.0.0 \
    ELMINYAWE_PORT=8191 \
    PORT="" \
    LOG_LEVEL=info \
    MAX_CONCURRENT_SOLVES=2 \
    WORKER_WAIT_TIMEOUT=5 \
    SOLVE_ATTEMPTS=10 \
    PAGE_FETCH_TIMEOUT=15 \
    ELMINYAWE_HEADLESS=false \
    ELMINYAWE_CHROMIUM_ARGS="" \
    ELMINYAWE_BROWSER=chromium \
    ELMINYAWE_RECYCLE_SOLVES=40 \
    ELMINYAWE_RECYCLE_SECONDS=900 \
    ELMINYAWE_INSPECT_TTL=60 \
    VOSK_MODEL_PATH=/app/models/vosk-model-small-en-us-0.15 \
    TZ=UTC

# --- system: virtual display (headed stealth mode) + fonts + certs -----------
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
        xvfb \
        fonts-liberation \
        fonts-dejavu-core \
        ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# --- engine driver (patchright) + API framework -------------------------------
RUN pip install --no-cache-dir patchright fastapi "uvicorn[standard]"

# --- reCAPTCHA v2 audio path (optional): ffmpeg + Vosk speech model -----------
#  Fully best-effort: if ANY step fails (offline mirror, apt hiccup, pip),
#  the build still succeeds and the v2 checkbox flow keeps working - only
#  the audio fallback is skipped (the engine reports it as unavailable).
RUN mkdir -p /app/models \
 && if [ "$INSTALL_AUDIO" = "true" ]; then \
        (apt-get update \
     && apt-get install -y --no-install-recommends ffmpeg \
     && rm -rf /var/lib/apt/lists/* \
     && pip install --no-cache-dir vosk \
     && python -c "import urllib.request; urllib.request.urlretrieve('https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip', '/tmp/model.zip')" \
     && python -c "import zipfile; zipfile.ZipFile('/tmp/model.zip').extractall('/app/models')" \
     && rm -f /tmp/model.zip \
     && python -c "import os; assert os.path.isdir('/app/models/vosk-model-small-en-us-0.15')" \
     && echo "[build] audio path installed (ffmpeg + Vosk model)" \
        ) || echo "[build] WARNING: audio path unavailable - reCAPTCHA v2 still works, only the audio fallback is skipped"; \
    else echo "[build] audio path disabled"; fi

# --- browsers used by the engine (with all their OS dependencies) -------------
#  chromium = default channel (patchright full build, new headless capable)
#  chrome   = real Google Chrome; activate with ELMINYAWE_BROWSER=chrome
#             or "browser": "chrome" (best-effort: if this download fails the
#             image still builds and the chromium channel keeps working)
RUN python -m patchright install --with-deps chromium
RUN if [ "$INSTALL_CHROME" = "true" ]; then \
        (python -m patchright install chrome || echo "[build] WARNING: chrome channel unavailable; chromium will be used"); \
    fi

WORKDIR /app

# --- application code (the elminyawe/ package + launcher + entrypoint) --------
COPY elminyawe/ /app/elminyawe/
COPY launch.py /app/launch.py
COPY start.sh /app/start.sh
RUN chmod +x /app/start.sh

EXPOSE 8191 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request as u,sys,os; p=os.environ.get('ELMINYAWE_PORT','8191'); r=u.urlopen('http://127.0.0.1:'+p+'/health',timeout=4); sys.exit(0 if r.getcode()==200 else 1)" || exit 1

CMD ["/app/start.sh"]
