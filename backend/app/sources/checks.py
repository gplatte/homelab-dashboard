"""Reachability checks for every service, plus the wildcard certificate's expiry."""
import asyncio
import socket
import ssl
import time
from datetime import datetime, timezone

import httpx


async def check_service(client: httpx.AsyncClient, svc: dict) -> dict:
    t0 = time.perf_counter()
    try:
        r = await client.get(svc["url"], timeout=5, follow_redirects=False)
        up = r.status_code < 500
        detail = str(r.status_code)
    except httpx.HTTPError as e:
        up, detail = False, type(e).__name__
    return {
        "name": svc["name"],
        "group": svc["group"],
        "link": svc.get("link"),
        "optional": svc.get("optional", False),
        "up": up,
        "detail": detail,
        "ms": round((time.perf_counter() - t0) * 1000),
    }


async def check_services(client: httpx.AsyncClient, services: list[dict]) -> list[dict]:
    return list(await asyncio.gather(*(check_service(client, s) for s in services)))


def _cert_not_after(host: str, port: int, sni: str) -> datetime:
    ctx = ssl.create_default_context()
    with socket.create_connection((host, port), timeout=5) as sock:
        with ctx.wrap_socket(sock, server_hostname=sni) as tls:
            cert = tls.getpeercert()
    return datetime.fromtimestamp(ssl.cert_time_to_seconds(cert["notAfter"]), tz=timezone.utc)


async def check_cert(cfg: dict) -> dict:
    not_after = await asyncio.to_thread(_cert_not_after, cfg["host"], cfg["port"], cfg["sni"])
    days = (not_after - datetime.now(timezone.utc)).days
    return {"sni": cfg["sni"], "expires": not_after.isoformat(), "days_left": days}
