# ELMINYAWE Solver v4.0.0 (repo: `con`)

Multi-captcha solving behind a self-hosted HTTP API — **Cloudflare Turnstile,
Google reCAPTCHA (v2 / v3 / Enterprise) and hCaptcha**, all solved locally by
a pooled stealth browser on your own machine. No third-party solving
services. White-labeled: the API speaks ELMINYAWE only.

> For use against properties you own or are explicitly authorized to test.

## Capabilities

| Provider | Flow | Status |
|---|---|---|
| Cloudflare Turnstile | local widget page + click loop → token | stable, pooled |
| reCAPTCHA v3 / Enterprise | render + `grecaptcha.execute(action)` → score token | stable, pooled |
| reCAPTCHA v2 | checkbox click; audio-challenge path (ffmpeg + Vosk STT) when escalated | checkbox stable; audio best-effort (datacenter IPs often get image puzzles — use a residential proxy) |
| hCaptcha | checkbox auto-pass harvest → token | auto-pass only (no image-puzzle solver; failures carry clear hints) |
| cf_clearance (experimental) | `/clearance`: navigate the real page, return cookies + UA | since v3.x |
| Auto-detection | `/detect` + `type=auto`: classify the page and dispatch | stable |

Engine (since v4): pooled long-lived Chromium workers, auto-recycled
(solves/age), crash-safe relaunch — 3-8x faster steady-state than
launch-per-request, with live pool state in `/health`.

## Quick start

```bash
docker build -t con-solver .
docker run -d -p 8191:8191 --shm-size=256m con-solver

curl http://localhost:8191/health
curl "http://localhost:8191/solve?url=https://example.com/login&sitekey=0x4AAA..."
```

Slimmer builds:

```bash
docker build --build-arg INSTALL_CHROME=false .   # no Google Chrome channel
docker build --build-arg INSTALL_AUDIO=false .    # no ffmpeg+Vosk (~50MB)
```

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | service info + endpoint map |
| GET | `/health` | health + live browser-pool state |
| GET | `/diagnose` | engine + IPv4/IPv6 path checks; `?selftest=true` runs a live Turnstile solve |
| GET/POST | `/detect` | classify the target page: provider + kind + sitekey (no solving) |
| GET/POST | `/solve` | **multi-captcha solve** — `type=auto` classifies and dispatches; `type=turnstile\|recaptcha_v2\|recaptcha_v3\|recaptcha_enterprise\|hcaptcha` pins one; *no `type` = turnstile (byte-compatible with v3.x clients)* |
| POST | `/v1` | full solve body — same parameters incl. optional `"type"` |
| GET/POST | `/recaptcha/v2` | solve a reCAPTCHA v2 checkbox (audio path included) |
| GET/POST | `/recaptcha/v3` | solve a v3 score token (+ optional `action`) |
| GET/POST | `/recaptcha/enterprise` | solve Enterprise score token (+ `action`) |
| GET/POST | `/hcaptcha/solve` | solve an hCaptcha checkbox |
| GET/POST | `/task` → `/result` | async solve (`"type"` supported); `GET /tasks` lists |
| GET/POST | `/siteverify` | verify any token through the right provider endpoint (Cloudflare / Google / hCaptcha) |
| GET/POST | `/clearance` | experimental: real-page navigation → cookies incl. `cf_clearance` + UA |

Token-first envelope for every provider:

```json
{
  "status": "ok",
  "message": "Challenge solved!",
  "version": "4.0.0",
  "result": { "token": "0./03A...", "provider": "recaptcha_v3", "sitekey": "...", "timing": {} },
  "solution": { "token": "0./03A...", "provider": "recaptcha_v3", "url": "...", "sitekey": "..." }
}
```

Failed solves carry targeted `result.hints` (IPv6-only Turnstile endpoints,
reCAPTCHA audio escalation on datacenter IPs, hCaptcha auto-pass failure, ...).

## Examples

```bash
# 1. what does this page use?
curl "http://localhost:8191/detect?url=https://target.com/login"
# -> {"provider": "recaptcha", "recaptcha_kind": "v3", "sitekey": "6Le...", "action": "home"}

# 2. solve anything (auto)
curl -X POST http://localhost:8191/v1 -H 'Content-Type: application/json' \
  -d '{"url": "https://target.com/login", "type": "auto", "maxTimeout": 60000}'

# 3. pin a provider
curl "http://localhost:8191/recaptcha/v3?url=https://target.com&sitekey=6Le...&action=login"
curl "http://localhost:8191/hcaptcha/solve?url=https://target.com&sitekey=10000000-...&proxy=user:pass@1.2.3.4:8080"

# 4. async
curl -X POST http://localhost:8191/task -H 'Content-Type: application/json' \
  -d '{"url": "https://target.com/login", "type": "recaptcha_v2", "sitekey": "6Le..."}'
curl "http://localhost:8191/result?task_id=<task_id>"

# 5. verify with the right provider (Cloudflare/Google/hCaptcha endpoint chosen automatically)
curl "http://localhost:8191/siteverify?token=<token>&secret=<secret>"
```

**Token rules (honest limits):** every captcha token is single-use — submit
each token exactly once. Official TEST sitekeys (e.g. Turnstile
`1x00000000000000000000AA`, reCAPTCHA `6LeIxAcTAAAAAJcZVRqyHh71UMIEGNQ_MXjiZKhI`,
hCaptcha `10000000-ffff-ffff-ffff-000000000001`) always pass and only verify
against their paired TEST secrets — they prove the pipeline, not production.
For `/clearance` replays: reuse the returned `user_agent` (and the same proxy);
`cf_clearance` is IP-bound.

## Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `ELMINYAWE_PORT` | `8191` | primary public API port |
| `PORT` | — | platform-injected alias port (Railway) |
| `MAX_CONCURRENT_SOLVES` | `2` | pooled browser workers (RAM guard) |
| `WORKER_WAIT_TIMEOUT` | `5` | seconds to wait for a free slot → `503 Busy` |
| `SOLVE_ATTEMPTS` | `10` | widget polling attempts |
| `ELMINYAWE_SOLVE_HARD_LIMIT` | `180` | absolute per-solve wall-clock guard |
| `ELMINYAWE_RECYCLE_SOLVES` / `_SECONDS` | `40` / `900` | pooled browser recycling |
| `ELMINYAWE_INSPECT_TTL` | `60` | sitekey auto-detection cache TTL (0 = off) |
| `ELMINYAWE_CLEARANCE_WAIT` | `45` | default wait for `/clearance` |
| `ELMINYAWE_HEADLESS` | `false` | `false` = headed on built-in Xvfb (best stealth) |
| `ELMINYAWE_BROWSER` | `chromium` | `chromium` \| `chrome` \| `msedge` |
| `ELMINYAWE_UA` | — | force a UA (default: real browser UA) |
| `ELMINYAWE_CHROMIUM_ARGS` | — | extra Chromium launch flags |
| `ELMINYAWE_AUDIO` | `true` | reCAPTCHA v2 audio path (needs the bundled model) |
| `VOSK_MODEL_PATH` | `/app/models/vosk-model-small-en-us-0.15` | Vosk model directory |
| `PAGE_FETCH_TIMEOUT` / `TASK_TTL_SECONDS` / `TASK_WAIT_TIMEOUT` / `LOG_LEVEL` | — | as in v3.x |

## Railway

One service only. Target Port = `8191` (or leave `8080` — the same process
binds both). Turnstile widgets routed through IPv6-only challenge endpoints
need **Settings → Networking → Outbound IPv6** (or an IPv6-capable `proxy`).
Run `/diagnose` to see which path applies to your host. reCAPTCHA audio works
best through residential proxies.

## Testing

```bash
pip install -r requirements-dev.txt
pytest tests/test_api.py tests/test_detect.py tests/test_captcha_detect.py  # no browser
pytest tests/test_e2e.py   # needs patchright chromium; uses official TEST keys
```

CI (GitHub Actions) runs the non-browser suites and byte-compiles every
source file on every push.
