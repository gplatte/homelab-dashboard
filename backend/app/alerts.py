"""Turn a state snapshot into a short list of problems worth looking at."""

CRITICAL, WARNING = "critical", "warning"


def build(state: dict, layout: dict) -> list[dict]:
    out: list[dict] = []

    def add(level, title, detail=""):
        out.append({"level": level, "title": title, "detail": detail})

    for src, err in state.get("errors", {}).items():
        add(CRITICAL, f"Can't reach {src}", err)

    pve = state.get("proxmox")
    if pve:
        if not [j for j in pve["backup_jobs"] if j["enabled"]]:
            add(CRITICAL, "No Proxmox backup jobs", "No guest is being backed up. Add a vzdump job to the NAS.")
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

    ha = state.get("home_assistant")
    if ha and ha["missing"]:
        add(WARNING, "Home Assistant entities missing", ", ".join(ha["missing"]))

    return out
