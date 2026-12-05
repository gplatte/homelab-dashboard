<script>
  import { api } from "./api.js";
  let { onlogin } = $props();
  let password = $state("");
  let error = $state("");
  let busy = $state(false);

  async function submit(e) {
    e.preventDefault();
    busy = true; error = "";
    try { await api.login(password); onlogin(); }
    catch (err) { error = err.message; }
    finally { busy = false; }
  }
</script>

<form class="login card" onsubmit={submit}>
  <h1>Homelab</h1>
  <label for="pw">Password</label>
  <!-- svelte-ignore a11y_autofocus -->
  <input id="pw" type="password" bind:value={password} autocomplete="current-password" autofocus />
  {#if error}<p class="err">{error}</p>{/if}
  <button class="primary" disabled={busy || !password}>{busy ? "Signing in…" : "Sign in"}</button>
</form>

<style>
  .login { max-width: 320px; margin: 15vh auto 0; display: grid; gap: 10px; }
  h1 { font-size: 20px; margin: 0 0 8px; }
  label { font-size: 13px; color: var(--ink-2); }
  input { font: inherit; padding: 10px 12px; border-radius: 8px; border: 1px solid var(--border-strong); background: var(--plane); color: var(--ink-1); }
  .err { color: var(--critical-text); font-size: 13px; margin: 0; }
</style>
