# ============================================================
#  ELMINYAWE Browser Pool (v4.0.0)
#  v3.x launched a fresh Chromium per solve (~2-4s + RAM per
#  request). v4.0.0 keeps MAX_CONCURRENT_SOLVES long-lived worker
#  threads, each owning its own browser (patchright sync API must
#  stay on its creating thread). Solves are dispatched through a
#  FIFO queue; each job carries a start-deadline so the "wait for
#  a free slot then 503 Busy" semantics of v3.x are preserved.
#
#  Reliability rules:
#    - a worker NEVER dies: every crash is caught, the browser is
#      discarded and relaunched fresh on the next job;
#    - browsers are recycled after ELMINYAWE_RECYCLE_SOLVES solves
#      or ELMINYAWE_RECYCLE_SECONDS of age (memory stability);
#    - a job needing a different channel/headless combination than
#      the worker's current launch config triggers a relaunch
#      (mixed-channel traffic stays correct, at relaunch cost);
#    - /health reports live pool state (ready workers, queue, last
#      engine error) instead of a static file check.
# ============================================================
from __future__ import annotations

import logging
import queue
import threading
import time
from dataclasses import dataclass, field
from typing import Optional

from . import config
from .engine import (
    TurnstileResult,
    close_browser,
    launch_browser,
    solve_with,
)

log = logging.getLogger("elminyawe.pool")

_QUEUE: "queue.Queue" = queue.Queue()
_START_LOCK = threading.Lock()
_STARTED = False
_STATES = []          # one dict per worker, for /health
_STATES_LOCK = threading.Lock()

LAUNCH_RETRIES = 3
LAUNCH_RETRY_DELAY = 1.5


@dataclass
class Job:
    params: dict                      # solve or clearance parameters
    start_deadline: float             # monotonic deadline to begin solving
    started: threading.Event = field(default_factory=threading.Event)
    done: threading.Event = field(default_factory=threading.Event)
    result: Optional[object] = None   # TurnstileResult | ClearanceOutcome
    cancelled: bool = False


def _busy_result(kind: str, reason: str):
    if kind == "clearance":
        from .clearance import ClearanceOutcome
        return ClearanceOutcome(status="busy", reason=reason)
    if kind.startswith("recaptcha"):
        from .engine import CaptchaResult
        return CaptchaResult(token=None, elapsed_time_seconds=0.0,
                             status="busy", reason=reason,
                             provider=kind)
    if kind == "hcaptcha":
        from .engine import CaptchaResult
        return CaptchaResult(token=None, elapsed_time_seconds=0.0,
                             status="busy", reason=reason, provider=kind)
    return TurnstileResult(turnstile_value=None, elapsed_time_seconds=0.0,
                           status="busy", reason=reason)


class _Worker(threading.Thread):

    def __init__(self, idx: int):
        super().__init__(daemon=True, name=f"elminyawe-worker-{idx}")
        self.idx = idx
        self._pw = None
        self._browser = None
        self._opts: Optional[tuple] = None      # (channel, headless)
        self._launched_at = 0.0
        self._solves = 0
        with _STATES_LOCK:
            _STATES.append({
                "worker": idx,
                "browser": None,
                "healthy": False,
                "solves": 0,
                "last_error": None,
            })

    # -------------------------------------------------- state helpers
    def _state(self) -> dict:
        with _STATES_LOCK:
            return _STATES[self.idx]

    def _mark(self, *, browser=None, healthy=None, error=None, solved=False):
        st = self._state()
        if browser is not None:
            st["browser"] = browser
        if healthy is not None:
            st["healthy"] = healthy
        if error is not None:
            st["last_error"] = error
        if solved:
            self._solves += 1
            st["solves"] = self._solves

    # -------------------------------------------------- browser mgmt
    def _drop_browser(self):
        close_browser(self._pw, self._browser)
        self._pw = self._browser = None
        self._opts = None

    def _ensure_browser(self, channel: str, headless: bool):
        opts = (channel or config.BROWSER_DEFAULT, bool(headless))
        now = time.time()
        recycle = (
            self._browser is not None
            and (self._solves >= config.RECYCLE_SOLVES
                 or now - self._launched_at >= config.RECYCLE_SECONDS)
        )
        if self._browser is None or opts != self._opts or recycle:
            if recycle:
                log.info("worker %d recycling browser (solves=%d, age=%.0fs)",
                         self.idx, self._solves, now - self._launched_at)
            self._drop_browser()
            last_exc = None
            for attempt in range(1, LAUNCH_RETRIES + 1):
                try:
                    self._pw, self._browser = launch_browser(opts[0], opts[1])
                    self._opts = opts
                    self._launched_at = time.time()
                    self._solves = 0
                    self._mark(browser=f"{opts[0]}({'headed' if not opts[1] else 'headless'})",
                               healthy=True, error=None)
                    return
                except Exception as exc:
                    last_exc = exc
                    self._mark(healthy=False, error=f"launch failed: {exc}")
                    log.warning("worker %d launch attempt %d/%d failed: %s",
                                self.idx, attempt, LAUNCH_RETRIES, exc)
                    time.sleep(LAUNCH_RETRY_DELAY)
            raise RuntimeError(f"browser launch failed after "
                               f"{LAUNCH_RETRIES} attempts: {last_exc}")

    # -------------------------------------------------- main loop
    def run(self):
        while True:
            job = _QUEUE.get()
            try:
                self._process(job)
            except Exception as exc:  # never let the worker die
                log.exception("worker %d crashed while processing", self.idx)
                try:
                    kind = (job.params or {}).get("kind", "solve")
                    job.result = TurnstileResult(
                        None, 0.0, "error", f"{type(exc).__name__}: {exc}") \
                        if kind != "clearance" else _busy_result("clearance",
                        f"{type(exc).__name__}: {exc}")
                except Exception:
                    pass
                try:
                    job.done.set()
                except Exception:
                    pass

    def _process(self, job: Job):
        params = job.params or {}
        kind = params.get("kind", "solve")

        if job.cancelled:
            job.result = _busy_result(kind, "request abandoned (wait timeout)")
            job.done.set()
            return

        if time.monotonic() > job.start_deadline:
            job.result = _busy_result(
                kind, "Solver busy: all worker slots are in use, retry shortly")
            job.done.set()
            return

        job.started.set()
        t0 = time.time()
        channel = params.get("channel") or config.BROWSER_DEFAULT
        headless = bool(params.get("headless", config.HEADLESS_DEFAULT))

        try:
            self._ensure_browser(channel, headless)
            if kind == "clearance":
                from .clearance import run_clearance
                job.result = run_clearance(
                    self._browser,
                    url=params["url"],
                    wait=params.get("wait") or config.CLEARANCE_WAIT_DEFAULT,
                    proxy=params.get("proxy"),
                    useragent=params.get("useragent"),
                    headless=headless,
                )
            elif kind in ("recaptcha_v2", "recaptcha_v3", "recaptcha_enterprise"):
                from .recaptcha import run_v2, run_v3
                enterprise = kind == "recaptcha_enterprise"
                if kind == "recaptcha_v2":
                    job.result = run_v2(
                        self._browser, url=params["url"],
                        sitekey=params["sitekey"], enterprise=False,
                        proxy=params.get("proxy"), headless=headless,
                        useragent=params.get("useragent"),
                        attempts=params.get("attempts"))
                else:
                    job.result = run_v3(
                        self._browser, url=params["url"],
                        sitekey=params["sitekey"],
                        action=params.get("action"), enterprise=enterprise,
                        proxy=params.get("proxy"), headless=headless,
                        useragent=params.get("useragent"),
                        attempts=params.get("attempts"))
            elif kind == "hcaptcha":
                from .hcaptcha import run as run_hcaptcha
                job.result = run_hcaptcha(
                    self._browser, url=params["url"],
                    sitekey=params["sitekey"],
                    proxy=params.get("proxy"), headless=headless,
                    useragent=params.get("useragent"),
                    attempts=params.get("attempts"))
            else:
                job.result = solve_with(
                    self._browser,
                    url=params["url"],
                    sitekey=params["sitekey"],
                    action=params.get("action"),
                    cdata=params.get("cdata"),
                    proxy=params.get("proxy"),
                    headless=headless,
                    useragent=params.get("useragent"),
                    attempts=params.get("attempts"),
                    channel=channel,
                )
        except Exception as exc:
            self._mark(healthy=False, error=f"{type(exc).__name__}: {exc}")
            # discard the browser: next job relaunches fresh
            try:
                self._drop_browser()
            except Exception:
                pass
            if kind == "clearance":
                from .clearance import ClearanceOutcome
                job.result = ClearanceOutcome(
                    status="error", url=params.get("url"),
                    reason=f"{type(exc).__name__}: {exc}",
                    elapsed=time.time() - t0)
            else:
                job.result = TurnstileResult(
                    None, round(time.time() - t0, 3), "error",
                    f"{type(exc).__name__}: {exc}")
        else:
            self._mark(solved=True)
        job.done.set()


def start_pool() -> None:
    """Spawn the worker threads (lazy: first submit starts the pool)."""
    global _STARTED
    with _START_LOCK:
        if _STARTED:
            return
        for i in range(config.MAX_CONCURRENT):
            _Worker(i).start()
        _STARTED = True
        log.info("browser pool ready: %d worker(s), channel=%s, headless=%s",
                 config.MAX_CONCURRENT, config.BROWSER_DEFAULT,
                 config.HEADLESS_DEFAULT)


def submit(params: dict, wait_timeout: float) -> Job:
    """Queue a job. The job must START within wait_timeout (monotonic)
    or the worker marks it busy - the v3.x slot-wait semantics."""
    start_pool()
    job = Job(params=params, start_deadline=time.monotonic() + max(0.0, wait_timeout))
    _QUEUE.put(job)
    return job


def status() -> dict:
    """Live pool snapshot for /health and /diagnose."""
    with _STATES_LOCK:
        workers = [dict(s) for s in _STATES]
    ready = sum(1 for w in workers if w.get("healthy"))
    last_error = None
    for w in workers:
        if w.get("last_error"):
            last_error = f"worker {w['worker']}: {w['last_error']}"
            break
    return {
        "workers": len(workers),
        "ready": ready,
        "queued": _QUEUE.qsize(),
        "recycle_solves": config.RECYCLE_SOLVES,
        "recycle_seconds": config.RECYCLE_SECONDS,
        "last_error": last_error,
        "detail": workers,
    }
