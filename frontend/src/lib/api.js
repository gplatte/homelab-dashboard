export class AuthError extends Error {}

async function req(method, path, body) {
  const r = await fetch(path, {
    method,
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-Dashboard": "1" },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (r.status === 401) throw new AuthError("login required");
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`);
  return data;
}

export const api = {
  state: () => req("GET", "/api/state"),
  login: (password) => req("POST", "/api/login", { password }),
  logout: () => req("POST", "/api/logout"),
  refresh: () => req("POST", "/api/refresh"),
  power: (vmid, action) => req("POST", `/api/proxmox/guests/${vmid}/power`, { action }),
  startGroup: (name) => req("POST", `/api/proxmox/groups/${name}/start`),
  ha: (entity_id, service, data) => req("POST", "/api/ha/call", { entity_id, service, data }),
};

export const bytes = (n) => {
  if (!n) return "0 B";
  const u = ["B", "KB", "MB", "GB", "TB"];
  const i = Math.min(u.length - 1, Math.floor(Math.log(n) / Math.log(1024)));
  return `${(n / 1024 ** i).toFixed(i >= 3 ? 1 : 0)} ${u[i]}`;
};

export const pct = (a, b) => (b ? Math.round((a / b) * 100) : 0);

export const duration = (s) => {
  s = Math.max(0, Math.floor(s));
  if (s < 60) return `${s}s`;
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  if (d) return `${d}d ${h}h`;
  return h ? `${h}h ${m}m` : `${m}m`;
};
