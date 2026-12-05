"""Home Assistant REST API: read the configured entities and call allowlisted services."""
import httpx

# Which service calls the dashboard may make, per domain. Anything else is refused.
ALLOWED_SERVICES = {
    "light": {"turn_on", "turn_off", "toggle"},
    "script": {"turn_on"},
    "climate": {"set_temperature", "set_hvac_mode"},
    "vacuum": {"start", "return_to_base", "pause"},
}


def _slim(s: dict) -> dict:
    a = s.get("attributes", {})
    keep = {k: a[k] for k in (
        "friendly_name", "brightness", "unit_of_measurement", "current_temperature", "temperature",
        "target_temp_low", "target_temp_high", "hvac_action", "hvac_modes", "battery_level", "device_class",
    ) if k in a}
    return {"entity_id": s["entity_id"], "state": s["state"], "attributes": keep, "last_changed": s.get("last_changed")}


class HomeAssistant:
    def __init__(self, client: httpx.AsyncClient, url: str, token: str, layout: dict):
        self._c = client
        self._url = url
        self._h = {"Authorization": f"Bearer {token}"}
        self.layout = layout

    def allowlist(self) -> set[str]:
        lay = self.layout
        ids = {lay["climate"], lay["vacuum"], *(s["entity_id"] for s in lay["scripts"])}
        for room in lay["rooms"]:
            ids.add(room["lights"])
            ids.update(room["extras"])
        return ids

    async def snapshot(self) -> dict:
        r = await self._c.get(f"{self._url}/api/states", headers=self._h)
        r.raise_for_status()
        states = {s["entity_id"]: s for s in r.json()}
        wanted = self.allowlist() | set(self.layout["people"])
        prefixes = tuple(self.layout["sensor_prefixes"])
        return {
            "entities": {eid: _slim(states[eid]) for eid in wanted if eid in states},
            "missing": sorted(eid for eid in wanted if eid not in states),
            "sensors": sorted(
                (_slim(s) for eid, s in states.items() if eid.startswith(prefixes) and s["state"] not in ("unknown", "unavailable")),
                key=lambda s: s["entity_id"],
            ),
        }

    async def call(self, domain: str, service: str, entity_id: str, data: dict | None = None) -> None:
        if service not in ALLOWED_SERVICES.get(domain, set()):
            raise PermissionError(f"{domain}.{service} not allowed")
        if entity_id not in self.allowlist() or not entity_id.startswith(domain + "."):
            raise PermissionError(f"{entity_id} not allowed")
        payload = {k: v for k, v in (data or {}).items() if k in ("brightness_pct", "temperature", "hvac_mode")}
        payload["entity_id"] = entity_id
        r = await self._c.post(f"{self._url}/api/services/{domain}/{service}", headers=self._h, json=payload)
        r.raise_for_status()
