"""Proxmox VE: node health, guests, storage, backup jobs, and guest power actions."""
import httpx


class Proxmox:
    def __init__(self, client: httpx.AsyncClient, url: str, token: str, node: str):
        self._c = client
        self._base = f"{url}/api2/json"
        self._h = {"Authorization": f"PVEAPIToken={token}"}
        self.node = node

    async def _get(self, path: str):
        r = await self._c.get(self._base + path, headers=self._h)
        r.raise_for_status()
        return r.json()["data"]

    async def snapshot(self) -> dict:
        status = await self._get(f"/nodes/{self.node}/status")
        guests = await self._get("/cluster/resources?type=vm")
        storage = await self._get("/cluster/resources?type=storage")
        backups = await self._get("/cluster/backup")
        nodes = await self._get("/cluster/resources?type=node")
        tasks = await self._get(f"/nodes/{self.node}/tasks?typefilter=vzdump&source=all&limit=20")
        not_backed_up = await self._get("/cluster/backup-info/not-backed-up")
        cpu = next((n.get("cpu", 0) for n in nodes if n.get("node") == self.node), 0)
        return {
            "node": {
                "name": self.node,
                "cpu": cpu,
                "cores": status["cpuinfo"]["cpus"],
                "mem_used": status["memory"]["used"],
                "mem_total": status["memory"]["total"],
                "uptime": status["uptime"],
                "loadavg": [float(x) for x in status["loadavg"]],
                "version": status.get("pveversion", ""),
            },
            "guests": sorted(
                (
                    {
                        "vmid": g["vmid"],
                        "type": g["type"],
                        "name": g.get("name", str(g["vmid"])),
                        "status": g["status"],
                        "cpu": g.get("cpu", 0),
                        "cores": g.get("maxcpu", 0),
                        "mem_used": g.get("mem", 0),
                        "mem_total": g.get("maxmem", 0),
                        "uptime": g.get("uptime", 0),
                    }
                    for g in guests
                    if not g.get("template")
                ),
                key=lambda g: g["vmid"],
            ),
            "storage": sorted(
                (
                    {"name": s["storage"], "used": s.get("disk", 0), "total": s.get("maxdisk", 0), "status": s.get("status")}
                    for s in storage
                    if s.get("node") == self.node and s.get("maxdisk")
                ),
                key=lambda s: s["name"],
            ),
            "backup_runs": [
                {"guest": t.get("id") or "all", "user": t.get("user"), "status": t.get("status"),
                 "start": t.get("starttime"), "end": t.get("endtime")}
                for t in tasks
                if t.get("endtime")
            ],
            "not_backed_up": [{"vmid": g["vmid"], "name": g.get("name", "")} for g in not_backed_up],
            "backup_jobs": [{"id": b.get("id"), "enabled": b.get("enabled", 1) != 0, "schedule": b.get("schedule")} for b in backups],
        }

    async def power(self, vmid: int, gtype: str, action: str) -> str:
        """action: start | shutdown. Returns the Proxmox task id (UPID)."""
        if action not in ("start", "shutdown"):
            raise ValueError(action)
        r = await self._c.post(f"{self._base}/nodes/{self.node}/{gtype}/{vmid}/status/{action}", headers=self._h)
        r.raise_for_status()
        return r.json()["data"]
