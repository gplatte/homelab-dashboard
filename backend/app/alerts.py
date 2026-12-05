"""Turn a state snapshot into a short list of problems worth looking at."""
import time

CRITICAL, WARNING = "critical", "warning"


BACKUP_MAX_AGE_H = 36


def build(state: dict, layout: dict, now: float | None = None) -> list[dict]:
    now = time.time() if now is None else now
    out: list[dict] = []

    def add(level, title, detail=""):
        out.append({"level": level, "title": title, "detail": detail})

    for src, err in state.get("errors", {}).items():
        add(CRITICAL, f"Can't reach {src}", err)

    pve = state.get("proxmox")
    if pve:
        if not [j for j in pve["backup_jobs"] if j["enabled"]]:
            add(CRITICAL, "No Proxmox backup jobs", "No guest is being backed up. Add a vzdump job to the NAS.")
        else:
            runs = sorted(pve.get("backup_runs", []), key=lambda r: r["end"], reverse=True)
            if not runs:
                add(WARNING, "No backup has run yet", "The nightly job hasn't completed a run.")
            else:
                last = runs[0]
                age_h = (now - last["end"]) / 3600
                if last["status"] != "OK":
                    level = WARNING if str(last["status"]).startswith("WARNINGS") else CRITICAL
                    add(level, "Last backup did not finish cleanly", f"{last['status']} ({age_h:.0f}h ago)")
                if age_h > BACKUP_MAX_AGE_H:
                    add(WARNING, f"No backup in {age_h:.0f} hours", "The nightly job should run at 3:00 AM.")
            exempt = set(layout["proxmox"].get("backup_exempt", []))
            missing = [g["name"] or str(g["vmid"]) for g in pve.get("not_backed_up", []) if g["vmid"] not in exempt]
            if missing:
                add(WARNING, "Guests not in any backup job", ", ".join(missing))
        node = pve["node"]
        if node["mem_total"] and node["mem_used"] / node["mem_total"] > 0.9:
            add(WARNING, "Host memory above 90%", f"{node['mem_used'] / node['mem_total']:.0%} used")
        for s in pve["storage"]:
            if s["total"] and s["used"] / s["total"] > 0.85:
                add(WARNING, f"Storage {s['name']} above 85%", f"{s['used'] / s['total']:.0%} used")
        arr = layout["proxmox"]["groups"].get("arr", {}).get("guests", [])
        stopped = [g["name"] for g in pve["guests"] if g["vmid"] in arr and g["status"] != "running"]
        if stopped:
            add(WARNING, "Arr stack partly down", ", ".join(stopped))

    down = [s["name"] for s in state.get("services", []) if not s["up"] and not s["optional"]]
    if down:
        add(CRITICAL if len(down) > 2 else WARNING, f"{len(down)} service{'s' if len(down) > 1 else ''} down", ", ".join(down))

    cert = state.get("cert")
    if cert and cert["days_left"] < layout["cert_check"]["warn_days"]:
        add(CRITICAL if cert["days_left"] < 7 else WARNING, "Wildcard certificate expiring", f"{cert['days_left']} days left")

    med = state.get("media") or {}
    vpn = med.get("vpn")
    if vpn and vpn["state"] == "leak":
        add(CRITICAL, "VPN leak", vpn["detail"])
    elif vpn and vpn["state"] == "down":
        add(CRITICAL, "Download VPN is down", "Kill switch is holding: the arr stack has no internet until the tunnel is back.")
    for a in med.get("arr", []):
        stuck = [i["title"] for i in a["items"] if i["stuck"]]
        if stuck:
            add(WARNING, f"{a['name']}: {len(stuck)} stuck in queue", ", ".join(stuck[:3]))
        for h in a["health"]:
            add(CRITICAL if h["level"] == "error" else WARNING, f"{a['name']} health {h['level']}", h["message"])

    ha = state.get("home_assistant")
    if ha and ha["missing"]:
        add(WARNING, "Home Assistant entities missing", ", ".join(ha["missing"]))

    return out
