# Homelab Dashboard

One page for a Proxmox homelab and Home Assistant: host and guest health, service
reachability, certificate expiry, home controls, and alerts for what needs attention.

![dashboard](docs/screenshot.png)

## Architecture

```
Browser ──HTTPS──> Nginx Proxy Manager ──> FastAPI (Docker)
                                              │  background poller, every 15 s
                                              ├── Proxmox VE API   (API token, dashboard@pve)
                                              ├── Home Assistant   (long-lived token)
                                              ├── Radarr / Sonarr / Chaptarr / Bazarr / Jellyfin
                                              ├── VPN exit check   (via FlareSolverr, every 10 min)
                                              ├── HTTP checks      (every service URL)
                                              └── TLS check        (wildcard cert expiry)
```

- **One snapshot, many readers.** A background task polls every source and keeps one
  in-memory snapshot. Browsers read `/api/state`; they never hold a service credential.
- **A failing source doesn't take the page down.** Each source fails on its own and
  shows up as an alert.
- **Least privilege.** The Proxmox token belongs to a `dashboard@pve` service account
  with `PVEAuditor` on `/` and a custom `DashboardPower` role (`VM.PowerMgmt`, `VM.Audit`)
  on `/vms`. It can read and power guests, nothing else.
- **VPN leak detection.** The download network only reaches the internet through a
  VPN with a kill switch. FlareSolverr lives on that network, so the dashboard asks it
  for its public IP and compares that with the home connection's IP: same IP means a
  leak, no answer means the tunnel is down. The home IP is compared, never stored.
- **Allowlisted controls.** Only guests in `controllable_guests` can be started or
  stopped, and only the entities and services listed in `config/dashboard.json` can be
  called in Home Assistant. The backend enforces this, not the UI.
- **Auth.** Single-user password (scrypt hash), signed HttpOnly SameSite=Strict
  cookie, and a required `X-Dashboard` header on every POST as a CSRF guard.

## Run locally

```bash
cd backend && uv venv ../.venv && uv pip install -p ../.venv -r requirements.txt -r requirements-dev.txt
../.venv/bin/pytest -q
../.venv/bin/uvicorn tests.fake_ha:app --port 8123 &     # optional fake Home Assistant
HA_URL=http://127.0.0.1:8123 HA_TOKEN=x PVE_URL=https://<proxmox>:8006 PVE_TOKEN=... DASH_SECRET_KEY=dev \
  DASH_PASSWORD_HASH=$(../.venv/bin/python -c "from app.auth import hash_password;print(hash_password('dev'))") \
  ../.venv/bin/uvicorn app.main:app --reload
cd ../frontend && npm install && npm run dev               # http://localhost:5173
```

## Deploy

```bash
cp .env.example .env                                  # tokens, auth mode, proxy IP
cp config/dashboard.example.json config/dashboard.json  # your services, guests, HA entities
docker compose up -d --build
```

Then add an NPM proxy host for your dashboard hostname → `<docker-host>:8010`
(wildcard cert, Force SSL, websockets on).

## Roadmap

- ~~v2: arr queues and stuck imports, Jellyfin now playing with transcode flags, VPN exit check~~
- AMP game server player count
- v3: fitness panel, job search countdown, Claude bridge and cron health, LM Studio
- Later: history in SQLite for sparklines; an off-site status page on AWS
