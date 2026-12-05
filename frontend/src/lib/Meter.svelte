<script>
  // A thin usage bar. Fill turns to a status color only when it crosses a threshold.
  let { label, value, max, detail = "", warn = 0.85, crit = 0.95 } = $props();
  const ratio = $derived(max ? Math.min(1, value / max) : 0);
  const level = $derived(ratio >= crit ? "critical" : ratio >= warn ? "warning" : "normal");
</script>

<div class="meter">
  <div class="row">
    <span class="label">{label}</span>
    <span class="value">{Math.round(ratio * 100)}%{#if level !== "normal"} <span class="flag {level}">{level === "critical" ? "×" : "!"}</span>{/if}</span>
  </div>
  <div class="track" role="meter" aria-label={label} aria-valuenow={Math.round(ratio * 100)} aria-valuemin="0" aria-valuemax="100">
    <div class="fill {level}" style="width: {ratio * 100}%"></div>
  </div>
  {#if detail}<div class="detail">{detail}</div>{/if}
</div>

<style>
  .meter { display: grid; gap: 6px; }
  .row { display: flex; justify-content: space-between; font-size: 13px; }
  .label { color: var(--ink-2); }
  .value { color: var(--ink-1); font-variant-numeric: tabular-nums; font-weight: 600; }
  .track { height: 6px; background: var(--grid); border-radius: 3px; overflow: hidden; }
  .fill { height: 100%; border-radius: 3px; background: var(--series-1); transition: width 0.4s; }
  .fill.warning { background: var(--warning); }
  .fill.critical { background: var(--critical); }
  .flag { font-size: 11px; padding: 0 5px; border-radius: 3px; color: #0b0b0b; }
  .flag.warning { background: var(--warning); }
  .flag.critical { background: var(--critical); color: #fff; }
  .detail { font-size: 12px; color: var(--ink-3); font-variant-numeric: tabular-nums; }
</style>
