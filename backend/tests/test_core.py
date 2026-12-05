import json
from pathlib import Path

import httpx
import pytest
import respx

from app import alerts, auth
from app.sources.homeassistant import HomeAssistant

LAYOUT = json.loads((Path(__file__).resolve().parents[2] / "config/dashboard.example.json").read_text())


def test_password_roundtrip():
    h = auth.hash_password("hunter2")
    assert auth.verify_password("hunter2", h)
    assert not auth.verify_password("hunter3", h)
    assert not auth.verify_password("x", "garbage")


def test_sessions_reject_tampering():
    s = auth.Sessions("k")
    tok = s.issue()
    assert s.valid(tok)
    assert not s.valid(tok + "x")
    assert not auth.Sessions("other").valid(tok)


def _pve(backups=(), guests=(), runs=None, not_backed_up=()):
    if runs is None:
        runs = [{"status": "OK", "end": 1_000_000}]
    return {"node": {"mem_used": 1, "mem_total": 10}, "storage": [], "backup_jobs": list(backups),
            "guests": list(guests), "backup_runs": runs, "not_backed_up": list(not_backed_up)}


def test_alert_on_missing_backups():
    out = alerts.build({"proxmox": _pve()}, LAYOUT)
    assert any(a["title"] == "No Proxmox backup jobs" for a in out)
    out = alerts.build({"proxmox": _pve(backups=[{"enabled": True}])}, LAYOUT)
    assert not any(a["title"] == "No Proxmox backup jobs" for a in out)


def test_alert_on_stopped_arr_guest_and_optional_service_ignored():
    state = {
        "proxmox": _pve(backups=[{"enabled": True}], guests=[{"vmid": 111, "name": "radarr", "status": "stopped"}]),
        "services": [{"name": "LM Studio", "up": False, "optional": True}],
    }
    titles = [a["title"] for a in alerts.build(state, LAYOUT, now=1_000_000)]
    assert titles == ["Arr stack partly down"]


def test_backup_freshness_and_coverage():
    job = [{"enabled": True}]
    hour = 3600
    fresh = alerts.build({"proxmox": _pve(job, runs=[{"status": "OK", "end": 0}])}, LAYOUT, now=10 * hour)
    assert fresh == []
    stale = alerts.build({"proxmox": _pve(job, runs=[{"status": "OK", "end": 0}])}, LAYOUT, now=40 * hour)
    assert [a["title"] for a in stale] == ["No backup in 40 hours"]
    failed = alerts.build({"proxmox": _pve(job, runs=[{"status": "job errors", "end": 0}])}, LAYOUT, now=hour)
    assert failed[0]["level"] == "critical"
    uncovered = alerts.build({"proxmox": _pve(job, not_backed_up=[{"vmid": 102, "name": "crafty"}, {"vmid": 130, "name": "new-ct"}])}, LAYOUT, now=1_000_000)
    assert [a["detail"] for a in uncovered] == ["new-ct"]


@pytest.mark.asyncio
async def test_ha_refuses_unlisted_entity_and_service():
    async with httpx.AsyncClient() as c:
        ha = HomeAssistant(c, "http://ha", "t", LAYOUT["home_assistant"])
        with pytest.raises(PermissionError):
            await ha.call("lock", "unlock", "lock.front_door")
        with pytest.raises(PermissionError):
            await ha.call("light", "turn_on", "light.not_in_layout")
        with pytest.raises(PermissionError):
            await ha.call("script", "turn_off", "script.living_room_tv_on")


@pytest.mark.asyncio
@respx.mock
async def test_ha_call_passes_only_known_fields():
    route = respx.post("http://ha/api/services/light/turn_on").mock(return_value=httpx.Response(200, json=[]))
    async with httpx.AsyncClient() as c:
        ha = HomeAssistant(c, "http://ha", "t", LAYOUT["home_assistant"])
        await ha.call("light", "turn_on", "light.library_lights", {"brightness_pct": 40, "evil": 1})
    assert json.loads(route.calls[0].request.content) == {"brightness_pct": 40, "entity_id": "light.library_lights"}


def _client(auth_on: bool):
    import os
    from fastapi.testclient import TestClient
    from app.main import app
    from app import config
    os.environ.update(PVE_URL="https://pve.test:8006", DASH_AUTH="on" if auth_on else "off", DASH_SECRET_KEY="k",
                      DASH_PASSWORD_HASH=auth.hash_password("pw"), HA_TOKEN="")
    app.state.settings = config.load()
    app.state.no_poll = True
    return TestClient(app)


def test_auth_off_allows_reads_but_still_needs_header_for_controls():
    with _client(False) as c:
        assert c.get("/api/state").status_code == 200
        assert c.post("/api/refresh").status_code == 403
        assert c.post("/api/proxmox/guests/101/power", json={"action": "shutdown"}, headers={"X-Dashboard": "1"}).status_code == 403


def test_auth_on_requires_login():
    with _client(True) as c:
        assert c.get("/api/state").status_code == 401
        assert c.post("/api/login", json={"password": "pw"}).status_code == 200
        assert c.get("/api/state").status_code == 200
