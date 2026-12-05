"""Homelab dashboard API. A background poller refreshes one in-memory snapshot;
the browser reads it from /api/state and never talks to the services directly."""
import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import alerts, auth, config
from .sources import checks, media
from .sources.homeassistant import HomeAssistant
from .sources.proxmox import Proxmox

log = logging.getLogger("dashboard")
STATIC = Path(__file__).resolve().parents[2] / "frontend/dist"


async def refresh(app: FastAPI) -> None:
    s: config.Settings = app.state.settings
    layout = s.layout
    state: dict = {"errors": {}}

    async def run(key, coro):
        try:
            state[key] = await coro
        except Exception as e:  # one bad source must not blank the whole page
            log.warning("%s failed: %s", key, e)
            state["errors"][key] = f"{type(e).__name__}: {e}"[:200]

    jobs = [
        run("proxmox", app.state.pve.snapshot()),
        run("services", checks.check_services(app.state.client, layout["services"])),
        run("cert", checks.check_cert(layout["cert_check"])),
    ]
    if app.state.ha:
        jobs.append(run("home_assistant", app.state.ha.snapshot()))
    m = layout.get("media")
    if m:
        state["media"] = {"arr": [], "jellyfin": None, "bazarr": None}

        async def arr(a: media.Arr):
            try:
                state["media"]["arr"].append(await a.snapshot())
            except Exception as e:
                state["errors"][a.name] = f"{type(e).__name__}: {e}"[:200]

        jobs += [arr(a) for a in app.state.arrs]
        if (b := m.get("bazarr")) and os.environ.get(b["key_env"]):
            jobs.append(run("_bazarr", media.bazarr(app.state.client, b["url"], os.environ[b["key_env"]])))
        if (j := m.get("jellyfin")) and os.environ.get(j["key_env"]):
            jobs.append(run("_jellyfin", media.jellyfin(app.state.client, j["url"], os.environ[j["key_env"]])))
        if (v := m.get("vpn")) and time.time() - app.state.vpn["checked"] > v["every_seconds"] and not app.state.vpn["running"]:
            asyncio.create_task(check_vpn(app, v["flaresolverr"]))
    await asyncio.gather(*jobs)
    if "media" in state:
        order = [a["name"] for a in (m.get("arr") or [])]
        state["media"]["arr"].sort(key=lambda a: order.index(a["name"]))
        state["media"]["bazarr"] = state.pop("_bazarr", None)
        state["media"]["jellyfin"] = state.pop("_jellyfin", None)
        state["media"]["jellyfin_link"] = (m.get("jellyfin") or {}).get("link")
        state["media"]["vpn"] = app.state.vpn["result"] and {**app.state.vpn["result"], "checked": app.state.vpn["checked"]}
        for k in ("_bazarr", "_jellyfin"):
            if k in state["errors"]:
                state["errors"][k.strip("_").capitalize()] = state["errors"].pop(k)
    state["alerts"] = alerts.build(state, layout)
    state["updated"] = time.time()
    app.state.snapshot = state


async def check_vpn(app: FastAPI, flaresolverr: str) -> None:
    app.state.vpn["running"] = True
    try:
        app.state.vpn["result"] = await media.vpn_check(app.state.client, flaresolverr)
    except Exception as e:  # home internet itself unreachable
        app.state.vpn["result"] = {"state": "unknown", "detail": f"{type(e).__name__}: {e}"[:160]}
    finally:
        app.state.vpn.update(checked=time.time(), running=False)


async def poller(app: FastAPI) -> None:
    while True:
        await refresh(app)
        await asyncio.sleep(app.state.settings.layout["poll_seconds"])


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = app.state.settings if hasattr(app.state, "settings") else config.load()
    if s.auth_enabled and not (s.password_hash and s.secret_key):
        raise RuntimeError("DASH_PASSWORD_HASH and DASH_SECRET_KEY must be set (or DASH_AUTH=off)")
    app.state.settings = s
    app.state.sessions = auth.Sessions(s.secret_key or "unused")
    app.state.client = httpx.AsyncClient(verify=s.verify_tls, timeout=8)
    app.state.pve = Proxmox(app.state.client, s.pve_url, s.pve_token, s.layout["proxmox"]["node"])
    app.state.ha = HomeAssistant(app.state.client, s.ha_url, s.ha_token, s.layout["home_assistant"]) if s.ha_token else None
    app.state.arrs = [
        media.Arr(app.state.client, a["name"], a["url"], a["api"], os.environ[a["key_env"]])
        for a in (s.layout.get("media") or {}).get("arr", [])
        if os.environ.get(a["key_env"])
    ]
    app.state.vpn = {"checked": 0.0, "running": False, "result": None}
    app.state.snapshot = {"errors": {}, "alerts": [], "updated": None}
    task = asyncio.create_task(poller(app)) if not getattr(app.state, "no_poll", False) else None
    yield
    if task:
        task.cancel()
    await app.state.client.aclose()


app = FastAPI(title="Homelab Dashboard", lifespan=lifespan)
guard = [Depends(auth.require_session)]


class Login(BaseModel):
    password: str


@app.post("/api/login")
async def login(body: Login, response: Response, request: Request):
    if not request.app.state.settings.auth_enabled:
        return {"ok": True}
    await asyncio.sleep(0.3)  # slows guessing
    if not auth.verify_password(body.password, request.app.state.settings.password_hash):
        raise HTTPException(401, "wrong password")
    response.set_cookie(auth.COOKIE, request.app.state.sessions.issue(), max_age=auth.MAX_AGE,
                        httponly=True, samesite="strict", secure=request.url.scheme == "https")
    return {"ok": True}


@app.post("/api/logout")
async def logout(response: Response):
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


@app.get("/api/health")
async def health():
    return {"ok": True}


@app.get("/api/state", dependencies=guard)
async def get_state(request: Request):
    snap = dict(request.app.state.snapshot)
    snap["auth"] = request.app.state.settings.auth_enabled
    snap["controls"] = {
        "guests": request.app.state.settings.layout["proxmox"]["controllable_guests"],
        "groups": {k: v["label"] for k, v in request.app.state.settings.layout["proxmox"]["groups"].items()},
        "ha": request.app.state.settings.layout["home_assistant"] if request.app.state.ha else None,
    }
    return snap


class Power(BaseModel):
    action: str


def _guest(request: Request, vmid: int) -> dict:
    pve = request.app.state.snapshot.get("proxmox") or {}
    for g in pve.get("guests", []):
        if g["vmid"] == vmid:
            return g
    raise HTTPException(404, "unknown guest")


@app.post("/api/proxmox/guests/{vmid}/power", dependencies=guard)
async def guest_power(vmid: int, body: Power, request: Request):
    if vmid not in request.app.state.settings.layout["proxmox"]["controllable_guests"]:
        raise HTTPException(403, "guest is not controllable from the dashboard")
    if body.action not in ("start", "shutdown"):
        raise HTTPException(400, "action must be start or shutdown")
    g = _guest(request, vmid)
    upid = await request.app.state.pve.power(vmid, g["type"], body.action)
    return {"task": upid}


@app.post("/api/proxmox/groups/{name}/start", dependencies=guard)
async def group_start(name: str, request: Request):
    group = request.app.state.settings.layout["proxmox"]["groups"].get(name)
    if not group:
        raise HTTPException(404, "unknown group")
    started = []
    for vmid in group["guests"]:  # in order: router first, then the apps
        g = _guest(request, vmid)
        if g["status"] != "running":
            await request.app.state.pve.power(vmid, g["type"], "start")
            started.append(g["name"])
            await asyncio.sleep(2)
    return {"started": started}


class HACall(BaseModel):
    entity_id: str
    service: str
    data: dict | None = None


@app.post("/api/ha/call", dependencies=guard)
async def ha_call(body: HACall, request: Request):
    ha: HomeAssistant | None = request.app.state.ha
    if not ha:
        raise HTTPException(503, "Home Assistant is not configured")
    try:
        await ha.call(body.entity_id.split(".")[0], body.service, body.entity_id, body.data)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    asyncio.create_task(refresh(request.app))
    return {"ok": True}


@app.post("/api/refresh", dependencies=guard)
async def force_refresh(request: Request):
    await refresh(request.app)
    return {"ok": True}


if STATIC.exists():
    app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        f = STATIC / path
        return FileResponse(f if path and f.is_file() else STATIC / "index.html")
