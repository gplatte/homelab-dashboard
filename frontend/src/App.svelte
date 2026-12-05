<script>
  import { onMount } from "svelte";
  import { api, AuthError, bytes, pct, duration } from "./lib/api.js";
  import Login from "./lib/Login.svelte";
  import Meter from "./lib/Meter.svelte";

  let state = $state(null);
  let authed = $state(true);
  let error = $state("");
  let busy = $state({});
  let toast = $state("");
  let now = $state(Date.now());

  async function load() {
    try { state = await api.state(); authed = true; error = ""; }
    catch (e) { if (e instanceof AuthError) authed = false; else error = e.message; }
  }

  async function act(key, fn, msg) {
    busy[key] = true;
    try { await fn(); toast = msg; setTimeout(() => (toast = ""), 3000); setTimeout(load, 1500); }
    catch (e) { toast = `Failed: ${e.message}`; setTimeout(() => (toast = ""), 5000); }
    finally { busy[key] = false; }
  }

  function confirmPower(g, action) {
    const verb = action === "start" ? "Start" : "Shut down";
    if (action === "start" || confirm(`${verb} ${g.name} (${g.vmid})?`))
      act(`g${g.vmid}`, () => api.power(g.vmid, action), `${verb} sent to ${g.name}`);
  }

  onMount(() => {
    load();
    const poll = setInterval(load, 10000);
    const tick = setInterval(() => (now = Date.now()), 1000);
    return () => { clearInterval(poll); clearInterval(tick); };
  });

  const pve = $derived(state?.proxmox);
  const ha = $derived(state?.home_assistant);
  const med = $derived(state?.media);
  const haCfg = $derived(state?.controls?.ha);
  const ent = (id) => ha?.entities?.[id];
  const ago = $derived(state?.updated ? Math.max(0, Math.round(now / 1000 - state.updated)) : null);
  const serviceGroups = $derived.by(() => {
    const out = {};
    for (const s of state?.services ?? []) (out[s.group] ??= []).push(s);
    return out;
  });
  const upCount = $derived((state?.services ?? []).filter((s) => s.up).length);
  const running = $derived((pve?.guests ?? []).filter((g) => g.status === "running").length);
  const lastBackup = $derived((pve?.backup_runs ?? []).reduce((a, r) => (!a || r.end > a.end ? r : a), null));
  const controllable = $derived(new Set(state?.controls?.guests ?? []));
  const STATUS_ICON = { critical: "×", warning: "!" };
</script>

{#if !authed}
  <Login onlogin={load} />
{:else}
  <header>
    <div>
      <h1>Homelab</h1>
      <span class="muted num">
        {#if ago === null}Loading…{:else}Updated {ago}s ago{/if}
        {#if error} · <span class="err">{error}</span>{/if}
      </span>
    </div>
    <div class="actions">
      <button onclick={() => act("refresh", api.refresh, "Refreshed")} disabled={busy.refresh}>Refresh</button>
      {#if state?.auth}<button onclick={async () => { await api.logout(); authed = false; }}>Sign out</button>{/if}
    </div>
  </header>

  <main>
    {#if state?.alerts?.length}
      <section class="alerts" aria-label="Alerts">
        {#each state.alerts as a}
          <div class="alert {a.level}">
            <span class="badge {a.level}" aria-hidden="true">{STATUS_ICON[a.level]}</span>
            <div><strong>{a.title}</strong> <span class="level">{a.level}</span>{#if a.detail}<div class="muted">{a.detail}</div>{/if}</div>
          </div>
        {/each}
      </section>
    {:else if state?.updated}
      <section class="alerts"><div class="alert good"><span class="badge good" aria-hidden="true">✓</span><strong>All clear</strong></div></section>
    {/if}

    <section class="stats">
      <div class="card stat"><span class="k">Services up</span><span class="v num">{upCount}<small>/{state?.services?.length ?? "–"}</small></span></div>
      <div class="card stat"><span class="k">Guests running</span><span class="v num">{running}<small>/{pve?.guests?.length ?? "–"}</small></span></div>
      <div class="card stat"><span class="k">Last backup</span><span class="v num">{lastBackup ? `${duration(now / 1000 - lastBackup.end)} ago` : "–"}</span>{#if lastBackup}<span class="muted">{lastBackup.status === "OK" ? "OK" : lastBackup.status}</span>{/if}</div>
      <div class="card stat"><span class="k">Cert renews in</span><span class="v num">{state?.cert ? `${state.cert.days_left}d` : "–"}</span></div>
    </section>

    <div class="grid">
      {#if pve}
        <section class="card">
          <h2>Proxmox host <span class="muted">{pve.node.cores} cores · load {pve.node.loadavg[0].toFixed(2)} · up {duration(pve.node.uptime)}</span></h2>
          <div class="meters">
            <Meter label="CPU" value={pve.node.cpu} max={1} />
            <Meter label="Memory" value={pve.node.mem_used} max={pve.node.mem_total} detail="{bytes(pve.node.mem_used)} of {bytes(pve.node.mem_total)}" />
            {#each pve.storage as s}
              <Meter label="Storage · {s.name}" value={s.used} max={s.total} detail="{bytes(s.used)} of {bytes(s.total)}" />
            {/each}
          </div>
        </section>
      {/if}

      {#if ha && haCfg}
        <section class="card home">
          <h2>Home</h2>
          <div class="people">
            {#each haCfg.people as pid}
              {@const p = ent(pid)}
              {#if p}<span class="pill {p.state === 'home' ? 'on' : ''}">{p.attributes.friendly_name ?? pid} · {p.state === "home" ? "Home" : "Away"}</span>{/if}
            {/each}
          </div>

          <div class="rooms">
            {#each haCfg.rooms as room}
              {@const l = ent(room.lights)}
              {#if l}
                <button class="tile {l.state === 'on' ? 'on' : ''}" disabled={busy[room.lights] || l.state === "unavailable"}
                  onclick={() => act(room.lights, () => api.ha(room.lights, "toggle"), `${room.name} lights toggled`)}>
                  <span class="t">{room.name}</span><span class="s">Lights {l.state}</span>
                </button>
              {/if}
              {#each room.extras as x}
                {@const e = ent(x)}
                {#if e}
                  <button class="tile {e.state === 'on' ? 'on' : ''}" disabled={busy[x] || e.state === "unavailable"}
                    onclick={() => act(x, () => api.ha(x, "toggle"), `${e.attributes.friendly_name} toggled`)}>
                    <span class="t">{e.attributes.friendly_name}</span><span class="s">{e.state}</span>
                  </button>
                {/if}
              {/each}
            {/each}
          </div>

          {#if ent(haCfg.climate)}
            {@const c = ent(haCfg.climate)}
            <div class="row climate">
              <div>
                <div class="big num">{c.attributes.current_temperature ?? "–"}°</div>
                <div class="muted">{c.attributes.friendly_name} · {c.state}{#if c.attributes.hvac_action} · {c.attributes.hvac_action}{/if}</div>
              </div>
              {#if c.attributes.temperature != null}
                <div class="stepper">
                  <button class="small" aria-label="Lower target" disabled={busy.climate}
                    onclick={() => act("climate", () => api.ha(haCfg.climate, "set_temperature", { temperature: c.attributes.temperature - 1 }), "Target lowered")}>−</button>
                  <span class="num">Target {c.attributes.temperature}°</span>
                  <button class="small" aria-label="Raise target" disabled={busy.climate}
                    onclick={() => act("climate", () => api.ha(haCfg.climate, "set_temperature", { temperature: c.attributes.temperature + 1 }), "Target raised")}>+</button>
                </div>
              {/if}
            </div>
          {/if}

          {#if ent(haCfg.vacuum)}
            {@const v = ent(haCfg.vacuum)}
            <div class="row">
              <div><strong>Rocky</strong> <span class="muted">{v.state}{#if v.attributes.battery_level != null} · {v.attributes.battery_level}%{/if}</span></div>
              <div class="btns">
                <button class="small" onclick={() => act("vac", () => api.ha(haCfg.vacuum, "start"), "Rocky started")} disabled={busy.vac}>Clean</button>
                <button class="small" onclick={() => act("vac", () => api.ha(haCfg.vacuum, "return_to_base"), "Rocky docking")} disabled={busy.vac}>Dock</button>
              </div>
            </div>
          {/if}

          <div class="btns scripts">
            {#each haCfg.scripts as s}
              <button class="small" disabled={busy[s.entity_id]} onclick={() => act(s.entity_id, () => api.ha(s.entity_id, "turn_on"), `${s.label} sent`)}>{s.label}</button>
            {/each}
          </div>

          {#if ha.sensors.length}
            <details>
              <summary class="muted">NAS and router sensors ({ha.sensors.length})</summary>
              <table class="sensors">
                <tbody>
                  {#each ha.sensors as s}
                    <tr><td>{s.attributes.friendly_name ?? s.entity_id}</td><td class="num">{s.state} {s.attributes.unit_of_measurement ?? ""}</td></tr>
                  {/each}
                </tbody>
              </table>
            </details>
          {/if}
        </section>
      {:else if state?.updated && !haCfg}
        <section class="card"><h2>Home</h2><p class="muted">Home Assistant isn't connected yet. Set <code>HA_TOKEN</code> to a long-lived access token.</p></section>
      {/if}

      {#if med}
        <section class="card media">
          <h2>Downloads</h2>
          {#if med.vpn}
            <div class="vpn {med.vpn.state}">
              <span class="dot {med.vpn.state === 'up' ? 'up' : med.vpn.state === 'unknown' ? 'off' : 'down'}" aria-hidden="true">{med.vpn.state === "up" ? "✓" : "×"}</span>
              {#if med.vpn.state === "up"}
                <span><strong>VPN up</strong> · exits in {med.vpn.city}, {med.vpn.country} · {med.vpn.org}</span>
              {:else if med.vpn.state === "leak"}
                <span><strong>VPN leak</strong> · {med.vpn.detail}</span>
              {:else if med.vpn.state === "down"}
                <span><strong>VPN down</strong> · kill switch holding, no downloads</span>
              {:else}
                <span><strong>VPN unknown</strong> · {med.vpn.detail}</span>
              {/if}
              <span class="muted num when">checked {duration(now / 1000 - med.vpn.checked)} ago</span>
            </div>
          {:else}
            <div class="vpn muted">Checking VPN…</div>
          {/if}

          {#each med.arr as a}
            <div class="arr">
              <div class="arr-head"><strong>{a.name}</strong> <span class="muted">{a.total ? `${a.total} in queue` : "Queue empty"}</span></div>
              {#each a.items as i}
                <div class="qi" class:stuck={i.stuck}>
                  <div class="qrow">
                    <span class="qt">{#if i.stuck}<span class="flag warning" aria-hidden="true">!</span> {/if}{i.title}</span>
                    <span class="muted num">{i.stuck ? "stuck" : i.status === "downloading" ? `${Math.round(i.progress * 100)}%${i.timeleft ? ` · ${i.timeleft}` : ""}` : i.status}</span>
                  </div>
                  {#if !i.stuck && i.status === "downloading"}
                    <div class="track"><div class="fill" style="width: {i.progress * 100}%"></div></div>
                  {/if}
                  {#if i.stuck && i.message}<div class="muted small">{i.message}</div>{/if}
                </div>
              {/each}
              {#each a.health as h}
                <div class="health"><span class="flag {h.level === 'error' ? 'critical' : 'warning'}" aria-hidden="true">{h.level === "error" ? "×" : "!"}</span> {h.message}</div>
              {/each}
            </div>
          {/each}

          {#if med.bazarr}
            <div class="arr">
              <div class="arr-head"><strong>Bazarr</strong>
                <span class="muted num">{med.bazarr.movies + med.bazarr.episodes ? `Missing subtitles: ${med.bazarr.movies} movies, ${med.bazarr.episodes} episodes` : "No missing subtitles"}{#if med.bazarr.provider_issues} · {med.bazarr.provider_issues} provider{med.bazarr.provider_issues > 1 ? "s" : ""} throttled{/if}</span>
              </div>
            </div>
          {/if}
        </section>

        <section class="card playing">
          <h2>Now playing {#if med.jellyfin_link}<a class="muted" href={med.jellyfin_link} target="_blank" rel="noopener">Jellyfin ↗</a>{/if}</h2>
          {#if med.jellyfin === null}
            <p class="muted">Jellyfin isn't connected yet. Set <code>JELLYFIN_KEY</code> to an API key from Dashboard › API Keys.</p>
          {:else if !med.jellyfin.length}
            <p class="muted">Nothing playing.</p>
          {:else}
            {#each med.jellyfin as p}
              <div class="np">
                <div class="qrow">
                  <span class="qt"><strong>{p.title}</strong></span>
                  <span class="mode {p.mode}">{p.mode === "direct" ? "Direct" : p.mode === "audio" ? "Audio converted" : "Video transcode"}</span>
                </div>
                <div class="muted small">{p.user} · {p.device}{p.paused ? " · paused" : ""}{#if p.mode !== "direct" && p.reasons.length} · {p.reasons.join(", ")}{/if}</div>
                <div class="track"><div class="fill" style="width: {p.progress * 100}%"></div></div>
              </div>
            {/each}
          {/if}
        </section>
      {/if}

      <section class="card services">
        <h2>Services</h2>
        {#each Object.entries(serviceGroups) as [group, list]}
          <h3>{group}</h3>
          <ul>
            {#each list as s}
              <li>
                <span class="dot {s.up ? 'up' : s.optional ? 'off' : 'down'}" aria-hidden="true">{s.up ? "✓" : "×"}</span>
                {#if s.link}<a href={s.link} target="_blank" rel="noopener">{s.name}</a>{:else}{s.name}{/if}
                <span class="muted num">{s.up ? `${s.ms} ms` : s.optional ? "offline" : `down (${s.detail})`}</span>
              </li>
            {/each}
          </ul>
        {/each}
      </section>

      {#if pve}
        <section class="card guests">
          <h2>
            Guests
            {#each Object.entries(state.controls.groups) as [name, label]}
              <button class="small" disabled={busy[`grp${name}`]}
                onclick={() => act(`grp${name}`, async () => { const r = await api.startGroup(name); toast = r.started.length ? `Started ${r.started.join(", ")}` : `${label} already running`; }, `${label} start sent`)}>
                Start {label.toLowerCase()}
              </button>
            {/each}
          </h2>
          <div class="table-wrap">
            <table>
              <thead><tr><th>ID</th><th>Name</th><th>Status</th><th class="r">CPU</th><th class="r">Memory</th><th></th></tr></thead>
              <tbody>
                {#each pve.guests as g}
                  <tr class:stopped={g.status !== "running"}>
                    <td class="num muted">{g.vmid}</td>
                    <td>{g.name} <span class="muted">{g.type === "qemu" ? "VM" : ""}</span></td>
                    <td><span class="dot {g.status === 'running' ? 'up' : 'off'}" aria-hidden="true">{g.status === "running" ? "✓" : "–"}</span> {g.status}</td>
                    <td class="r num">{g.status === "running" ? `${(g.cpu * 100).toFixed(1)}%` : ""}</td>
                    <td class="r num">{g.status === "running" ? `${bytes(g.mem_used)} / ${bytes(g.mem_total)}` : ""}</td>
                    <td class="r">
                      {#if controllable.has(g.vmid)}
                        {#if g.status === "running"}
                          <button class="small" disabled={busy[`g${g.vmid}`]} onclick={() => confirmPower(g, "shutdown")}>Stop</button>
                        {:else}
                          <button class="small" disabled={busy[`g${g.vmid}`]} onclick={() => confirmPower(g, "start")}>Start</button>
                        {/if}
                      {/if}
                    </td>
                  </tr>
                {/each}
              </tbody>
            </table>
          </div>
        </section>
      {/if}
    </div>
  </main>

  {#if toast}<div class="toast" role="status">{toast}</div>{/if}
{/if}

<style>
  header { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 20px 24px 8px; max-width: 1400px; margin: 0 auto; flex-wrap: wrap; }
  h1 { font-size: 22px; margin: 0; }
  .actions { display: flex; gap: 8px; }
  main { padding: 8px 24px 40px; max-width: 1400px; margin: 0 auto; display: grid; grid-template-columns: minmax(0, 1fr); gap: 16px; }
  .err { color: var(--critical-text); }

  .alerts { display: grid; gap: 8px; }
  .alert { display: flex; gap: 12px; align-items: flex-start; padding: 12px 14px; border-radius: 10px; background: var(--surface); border: 1px solid var(--border); border-left: 4px solid var(--ink-3); }
  .alert.critical { border-left-color: var(--critical); }
  .alert.warning { border-left-color: var(--warning); }
  .alert.good { border-left-color: var(--good); }
  .level { font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--ink-3); margin-left: 6px; }
  .badge { flex: none; width: 22px; height: 22px; border-radius: 50%; display: grid; place-items: center; font-weight: 700; font-size: 13px; color: #fff; }
  .badge.critical { background: var(--critical); }
  .badge.warning { background: var(--warning); color: #0b0b0b; }
  .badge.good { background: var(--good); }

  .stats { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px; }
  .stat { display: grid; gap: 4px; }
  .stat .k { font-size: 13px; color: var(--ink-2); }
  .stat .v { font-size: 28px; font-weight: 600; line-height: 1.1; }
  .stat small { font-size: 15px; color: var(--ink-3); font-weight: 500; }

  .grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; align-items: start; }
  .guests, .services { grid-column: 1 / -1; }
  .meters { display: grid; gap: 16px; }

  .people { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 14px; }
  .pill { font-size: 12px; padding: 4px 10px; border-radius: 999px; border: 1px solid var(--border-strong); color: var(--ink-2); }
  .pill.on { border-color: var(--good); color: var(--good-text); }
  .rooms { display: grid; grid-template-columns: repeat(auto-fill, minmax(130px, 1fr)); gap: 8px; margin-bottom: 14px; }
  .tile { display: grid; gap: 2px; text-align: left; padding: 10px 12px; min-height: 60px; border-radius: 10px; }
  .tile .t { font-weight: 600; }
  .tile .s { font-size: 12px; color: var(--ink-3); text-transform: capitalize; }
  .tile.on { background: var(--on-wash); border-color: var(--series-1); }
  .row { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 12px 0; border-top: 1px solid var(--grid); flex-wrap: wrap; }
  .big { font-size: 28px; font-weight: 600; }
  .stepper { display: flex; align-items: center; gap: 10px; }
  .btns { display: flex; gap: 8px; flex-wrap: wrap; }
  .scripts { padding-top: 12px; border-top: 1px solid var(--grid); }
  details { margin-top: 12px; }
  summary { cursor: pointer; font-size: 13px; }
  .sensors td { padding: 4px 0; font-size: 13px; border-bottom: 1px solid var(--grid); }
  .sensors td:last-child { text-align: right; }

  .services h3 { font-size: 12px; color: var(--ink-3); font-weight: 500; margin: 12px 0 4px; }
  .services h3:first-of-type { margin-top: 0; }
  ul { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); column-gap: 16px; }
  li { display: flex; align-items: center; gap: 8px; padding: 5px 0; }
  li a { text-decoration: none; }
  li a:hover { text-decoration: underline; }
  li .muted { margin-left: auto; font-size: 12px; }
  .dot { flex: none; width: 16px; height: 16px; border-radius: 50%; display: inline-grid; place-items: center; font-size: 10px; font-weight: 700; color: #fff; vertical-align: -3px; }
  .dot.up { background: var(--good); }
  .dot.down { background: var(--critical); }
  .dot.off { background: var(--ink-3); }


  .vpn { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; padding-bottom: 12px; }
  .vpn .when { margin-left: auto; font-size: 12px; }
  .arr { padding: 10px 0; border-top: 1px solid var(--grid); }
  .arr-head { display: flex; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
  .arr-head .muted { font-size: 13px; }
  .qi { padding-top: 8px; }
  .qrow { display: flex; justify-content: space-between; gap: 12px; align-items: baseline; }
  .qt { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; min-width: 0; }
  .qrow .muted { flex: none; font-size: 12px; }
  .small { font-size: 12px; }
  .track { height: 4px; background: var(--grid); border-radius: 2px; overflow: hidden; margin-top: 5px; }
  .track .fill { height: 100%; background: var(--series-1); border-radius: 2px; }
  .health { font-size: 13px; padding-top: 8px; color: var(--ink-2); }
  .flag { display: inline-grid; place-items: center; min-width: 16px; height: 16px; font-size: 11px; font-weight: 700; border-radius: 3px; padding: 0 3px; }
  .flag.warning { background: var(--warning); color: #0b0b0b; }
  .flag.critical { background: var(--critical); color: #fff; }
  .np { padding: 10px 0; border-top: 1px solid var(--grid); }
  .np:first-of-type { border-top: 0; padding-top: 0; }
  .mode { flex: none; font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: 999px; border: 1px solid var(--border-strong); color: var(--ink-2); }
  .mode.direct { border-color: var(--good); color: var(--good-text); }
  .mode.video { border-color: var(--serious); color: var(--ink-1); background: color-mix(in srgb, var(--serious) 18%, transparent); }
  .card h2 a { text-transform: none; letter-spacing: 0; font-weight: 500; text-decoration: none; }

  .table-wrap { overflow-x: auto; }
  table { width: 100%; border-collapse: collapse; }
  th { text-align: left; font-size: 12px; font-weight: 500; color: var(--ink-3); padding: 6px 8px; border-bottom: 1px solid var(--border-strong); }
  td { padding: 6px 8px; border-bottom: 1px solid var(--grid); white-space: nowrap; }
  .r { text-align: right; }
  tr.stopped td { color: var(--ink-3); }

  .toast { position: fixed; bottom: 20px; left: 50%; transform: translateX(-50%); background: var(--ink-1); color: var(--plane); padding: 10px 16px; border-radius: 10px; font-size: 13px; max-width: calc(100vw - 32px); }

  @media (max-width: 900px) {
    .grid { grid-template-columns: minmax(0, 1fr); }
    .stats { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  }
  @media (max-width: 520px) {
    header, main { padding-left: 16px; padding-right: 16px; }
    .stat .v { font-size: 22px; }
  }
</style>
