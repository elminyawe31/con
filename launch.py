"""ELMINYAWE launcher: one process, one app, explicit listener sockets.

Port architecture (v3.4.0, unchanged): the API gateway is the single public
entry on ELMINYAWE_PORT (8191). If the platform injects its own PORT (Railway
does: 8080), the SAME process/app binds it as an extra alias socket, so
whatever the platform's target port is, requests reach the API. The solving
worker itself has no TCP port at all (private Chromium pipe).
"""
import asyncio
import os
import socket
import sys


def resolve_listeners(env=None):
    """Return the ordered unique port list.

    1) ELMINYAWE_PORT (default 8191)  -> primary public API port, always first
    2) PORT (platform-injected, e.g. Railway 8080) -> compat alias, only when
       it is a valid port number and different from the primary
    """
    env = os.environ if env is None else env
    try:
        primary = int(str(env.get("ELMINYAWE_PORT", "8191")).strip() or 8191)
    except (TypeError, ValueError):
        primary = 8191
    if not (1 <= primary <= 65535):
        primary = 8191

    ports = [primary]
    raw = str(env.get("PORT", "") or "").strip()
    if raw.isdigit():
        alias = int(raw)
        if 1 <= alias <= 65535 and alias != primary:
            ports.append(alias)
    return ports


def open_sockets(host, ports):
    socks = []
    for port in ports:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind((host, port))
        s.listen(2048)
        s.set_inheritable(True)
        socks.append(s)
    return socks


def main():
    host = os.environ.get("HOST", "0.0.0.0")
    ports = resolve_listeners()
    socks = open_sockets(host, ports)
    os.environ["ELMINYAWE_LISTENERS"] = ",".join(str(p) for p in ports)

    import uvicorn
    from elminyawe.api import app  # noqa: F401  (single shared app instance)

    for port in ports:
        print(f"[ELMINYAWE] API listening on {host}:{port}", flush=True)
    print("[ELMINYAWE] worker: pooled browsers (in-process Chromium, no port)",
          flush=True)

    cfg = uvicorn.Config("elminyawe.api:app", log_level="info", workers=1)
    server = uvicorn.Server(cfg)
    asyncio.run(server.serve(sockets=socks))
    return 0


if __name__ == "__main__":
    sys.exit(main() or 0)
