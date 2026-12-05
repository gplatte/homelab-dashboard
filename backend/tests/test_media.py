import httpx
import pytest
import respx

from app.sources import media

ARR = "http://arr"


@pytest.mark.asyncio
@respx.mock
async def test_arr_flags_stuck_imports_and_hides_update_notices():
    respx.get(url__startswith=f"{ARR}/api/v3/queue").mock(return_value=httpx.Response(200, json={"totalRecords": 2, "records": [
        {"movie": {"title": "Dune: Part Two", "year": 2024}, "size": 100, "sizeleft": 0, "status": "completed",
         "trackedDownloadState": "importPending", "trackedDownloadStatus": "warning",
         "statusMessages": [{"messages": ["Move Status: FAILURE"]}]},
        {"series": {"title": "Shogun"}, "episode": {"seasonNumber": 1, "episodeNumber": 3}, "size": 200, "sizeleft": 50,
         "status": "downloading", "trackedDownloadState": "downloading", "trackedDownloadStatus": "ok"},
    ]}))
    respx.get(f"{ARR}/api/v3/health").mock(return_value=httpx.Response(200, json=[
        {"type": "warning", "source": "UpdateCheck", "message": "New update"},
        {"type": "error", "source": "DownloadClientCheck", "message": "Unable to reach NZBGet"},
    ]))
    async with httpx.AsyncClient() as c:
        snap = await media.Arr(c, "Radarr", ARR, "v3", "k").snapshot()
    dune, shogun = snap["items"]
    assert dune["title"] == "Dune: Part Two (2024)" and dune["stuck"] and dune["message"] == "Move Status: FAILURE"
    assert shogun["title"] == "Shogun S01E03" and not shogun["stuck"] and shogun["progress"] == 0.75
    assert [h["source"] for h in snap["health"]] == ["DownloadClientCheck"]


@pytest.mark.asyncio
@respx.mock
async def test_jellyfin_tells_audio_only_conversion_from_video_transcode():
    respx.get(url__startswith="http://jf/Sessions").mock(return_value=httpx.Response(200, json=[
        {"UserName": "a", "NowPlayingItem": {"Name": "Dune", "RunTimeTicks": 100}, "PlayState": {"PlayMethod": "Transcode", "PositionTicks": 25},
         "TranscodingInfo": {"IsVideoDirect": True, "TranscodeReasons": ["AudioCodecNotSupported"]}},
        {"UserName": "b", "NowPlayingItem": {"Name": "Ep", "SeriesName": "Show", "ParentIndexNumber": 2, "IndexNumber": 5},
         "PlayState": {"PlayMethod": "Transcode"}, "TranscodingInfo": {"IsVideoDirect": False}},
        {"UserName": "c", "NowPlayingItem": {"Name": "X"}, "PlayState": {"PlayMethod": "DirectPlay"}},
        {"UserName": "idle"},
    ]))
    async with httpx.AsyncClient() as c:
        out = await media.jellyfin(c, "http://jf", "k")
    assert [(s["title"], s["mode"]) for s in out] == [("Dune", "audio"), ("Show S02E05", "video"), ("X", "direct")]
    assert out[0]["progress"] == 0.25


def _fs(ip):
    return httpx.Response(200, json={"status": "ok", "solution": {"response": f'<html><body><pre>{{"ip": "{ip}", "city": "Chicago", "country": "US", "org": "AS1 PacketHub S.A."}}</pre></body></html>'}})


@pytest.mark.asyncio
@respx.mock
async def test_vpn_up_leak_and_down():
    respx.get("https://ipinfo.io/json").mock(return_value=httpx.Response(200, json={"ip": "1.1.1.1"}))
    route = respx.post("http://fs/v1")
    async with httpx.AsyncClient() as c:
        route.mock(return_value=_fs("2.2.2.2"))
        up = await media.vpn_check(c, "http://fs")
        route.mock(return_value=_fs("1.1.1.1"))
        leak = await media.vpn_check(c, "http://fs")
        route.mock(side_effect=httpx.ConnectTimeout("x"))
        down = await media.vpn_check(c, "http://fs")
    assert up == {"state": "up", "city": "Chicago", "country": "US", "org": "PacketHub S.A."}
    assert "1.1.1.1" not in str(up)
    assert leak["state"] == "leak" and down["state"] == "down"
