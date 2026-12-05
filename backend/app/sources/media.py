"""Media stack: *arr queues and health, Bazarr wanted counts, Jellyfin sessions,
and a VPN exit check for the isolated download network."""
import asyncio

import httpx

STUCK_STATES = {"importPending", "importBlocked", "failedPending"}
IGNORED_HEALTH = {"UpdateCheck"}  # "new version available" is noise on a dashboard


class Arr:
    """Radarr, Sonarr, and Readarr forks (Chaptarr) share one API shape."""

    def __init__(self, client: httpx.AsyncClient, name: str, url: str, api: str, key: str):
        self._c, self.name, self._base, self._h = client, name, f"{url.rstrip('/')}/api/{api}", {"X-Api-Key": key}

    async def _get(self, path: str):
        r = await self._c.get(self._base + path, headers=self._h)
        r.raise_for_status()
        return r.json()

    async def snapshot(self) -> dict:
        queue, health = await asyncio.gather(self._get("/queue?pageSize=50&includeMovie=true&includeSeries=true&includeEpisode=true"), self._get("/health"))
        items = []
        for q in queue.get("records", []):
            title = q.get("title") or ""
            if q.get("series") and q.get("episode"):
                e = q["episode"]
                title = f"{q['series']['title']} S{e.get('seasonNumber', 0):02d}E{e.get('episodeNumber', 0):02d}"
            elif q.get("movie"):
                title = f"{q['movie']['title']} ({q['movie'].get('year', '')})"
            size, left = q.get("size") or 0, q.get("sizeleft") or 0
            state = q.get("trackedDownloadState", "")
            msgs = [m for sm in q.get("statusMessages", []) for m in sm.get("messages", [])]
            items.append({
                "title": title,
                "status": q.get("status", ""),
                "state": state,
                "progress": (size - left) / size if size else 0,
                "timeleft": q.get("timeleft"),
                "stuck": state in STUCK_STATES or q.get("trackedDownloadStatus") in ("warning", "error"),
                "message": (msgs[0] if msgs else q.get("errorMessage") or "")[:160],
            })
        return {
            "name": self.name,
            "total": queue.get("totalRecords", len(items)),
            "items": items,
            "health": [
                {"level": h["type"], "source": h["source"], "message": h["message"]}
                for h in health
                if h.get("source") not in IGNORED_HEALTH
            ],
        }


async def bazarr(client: httpx.AsyncClient, url: str, key: str) -> dict:
    r = await client.get(f"{url.rstrip('/')}/api/badges", headers={"X-API-KEY": key})
    r.raise_for_status()
    b = r.json()
    return {"movies": b.get("movies", 0), "episodes": b.get("episodes", 0), "provider_issues": b.get("providers", 0)}


async def jellyfin(client: httpx.AsyncClient, url: str, key: str) -> list[dict]:
    r = await client.get(f"{url.rstrip('/')}/Sessions?activeWithinSeconds=960",
                         headers={"Authorization": f'MediaBrowser Token="{key}"'})
    r.raise_for_status()
    out = []
    for s in r.json():
        item = s.get("NowPlayingItem")
        if not item:
            continue
        name = item.get("Name", "")
        if item.get("SeriesName"):
            name = f"{item['SeriesName']} S{item.get('ParentIndexNumber', 0):02d}E{item.get('IndexNumber', 0):02d}"
        play = s.get("PlayState", {})
        tx = s.get("TranscodingInfo") or {}
        method = play.get("PlayMethod", "")
        if method == "Transcode" and tx.get("IsVideoDirect"):
            mode = "audio"      # video copied, only audio converted: HDR survives
        elif method == "Transcode":
            mode = "video"      # full video transcode: HDR lost, CPU heavy
        else:
            mode = "direct"
        ticks, pos = item.get("RunTimeTicks") or 0, play.get("PositionTicks") or 0
        out.append({
            "title": name,
            "user": s.get("UserName", ""),
            "device": s.get("DeviceName", ""),
            "client": s.get("Client", ""),
            "paused": play.get("IsPaused", False),
            "progress": pos / ticks if ticks else 0,
            "mode": mode,
            "reasons": tx.get("TranscodeReasons", []),
            "bitrate": tx.get("Bitrate"),
        })
    return out


async def _ipinfo_direct(client: httpx.AsyncClient) -> dict:
    r = await client.get("https://ipinfo.io/json", timeout=10)
    r.raise_for_status()
    return r.json()


async def _ipinfo_via_flaresolverr(client: httpx.AsyncClient, flaresolverr: str) -> dict:
    import json, re
    r = await client.post(f"{flaresolverr.rstrip('/')}/v1", timeout=70,
                          json={"cmd": "request.get", "url": "https://ipinfo.io/json", "maxTimeout": 45000})
    r.raise_for_status()
    body = r.json()
    if body.get("status") != "ok":
        raise RuntimeError(body.get("message", "FlareSolverr error"))
    html = body["solution"]["response"]
    text = re.sub(r"<[^>]+>", "", html)
    return json.loads(text[text.index("{"): text.rindex("}") + 1])


async def vpn_check(client: httpx.AsyncClient, flaresolverr: str) -> dict:
    """Compare the download network's public IP (seen through FlareSolverr, which only
    reaches the internet through the VPN) with the home connection's IP. The home IP
    is compared, never returned."""
    home = await _ipinfo_direct(client)
    try:
        exit_ = await _ipinfo_via_flaresolverr(client, flaresolverr)
    except Exception as e:  # kill switch: no tunnel means no internet for the arr network
        return {"state": "down", "detail": f"{type(e).__name__}: {e}"[:160]}
    if exit_.get("ip") == home.get("ip"):
        return {"state": "leak", "detail": "Download traffic is leaving through the home connection"}
    return {"state": "up", "city": exit_.get("city"), "country": exit_.get("country"),
            "org": (exit_.get("org") or "").split(" ", 1)[-1]}
