// The Layers panel: what each lamp is set to, and why. Read-only.
//
// One plain web component with no build step and no dependencies. It borrows nothing
// from Home Assistant's frontend but the menu button, so a frontend update has little
// to break. The data comes from the `layers/subscribe` websocket command
// (websocket.py), which sends everything again whenever something changes; the lamps'
// own states come from `hass`.

const STATUS = {
  ok: ["All delivered", "ok"],
  pending: ["Sending", "warn"],
  failed: ["Failed", "bad"],
  shadow: ["Watch only: Apply is off", "warn"],
};
const POLICY = {
  take_back: "Take it back: the layers on the lamp are dropped",
  edit_active: "Edit the active layer: the change goes into the layer on top",
  base_keep_layers: "Keep the layers: the change becomes the base",
  reassert: "Put the layers back: a change from the device itself is undone",
  manual_layer: "Becomes the manual layer",
};
const POLICY_SHORT = {
  take_back: "take it back", edit_active: "edit the active layer",
  base_keep_layers: "keep the layers", reassert: "put the layers back",
  replay: "replayed", manual_layer: "manual layer",
};
const SOURCE = {
  user: "a person", automation: "an automation or scene", device: "the device or its app",
};
const DIVERGED = {
  delivery: "The lamp didn't take the last command.",
  partial: "Someone changed part of it by hand.",
  colour: "The lamp can't show the colour asked for.",
  manual_keep: "It shows a change made by hand; the layers are kept underneath.",
  unsynced: "Out of step with its layers. Layers sync puts it right.",
};
const SETUP_PATH = "/config/integrations/integration/layers";

const esc = (v) => String(v ?? "").replace(/[&<>"']/g,
  (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

const CSS = `
:host { display: block; container-type: inline-size; min-height: 100vh; background: var(--primary-background-color);
  color: var(--primary-text-color); font-family: var(--ha-font-family-body, Roboto, sans-serif); }
.bar { display: flex; align-items: center; gap: 12px; height: var(--header-height, 56px);
  padding: 0 12px; background: var(--app-header-background-color, var(--primary-color));
  color: var(--app-header-text-color, white); position: sticky; top: 0; z-index: 2; }
.bar h1 { font-size: 20px; font-weight: 400; margin: 0; flex: 1; }
.bar a { color: inherit; font-size: 14px; text-decoration: none; border: 1px solid currentColor;
  border-radius: 16px; padding: 4px 12px; opacity: .9; }
main { max-width: 1280px; margin: 0 auto; padding: 16px; }
.summary { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 16px; margin-bottom: 12px;
  color: var(--secondary-text-color); font-size: 14px; }
.chip { display: inline-block; font-size: 12px; line-height: 18px; padding: 1px 8px;
  border-radius: 10px; white-space: nowrap; background: var(--secondary-background-color);
  color: var(--secondary-text-color); }
.chip.top { background: rgba(var(--rgb-primary-color, 3,169,244), .16); color: var(--primary-color); }
.chip.ok { background: rgba(var(--rgb-success-color, 67,160,71), .16); color: var(--success-color, #43a047); }
.chip.warn { background: rgba(var(--rgb-warning-color, 255,166,0), .18); color: var(--warning-color, #ffa600); }
.chip.bad { background: rgba(var(--rgb-error-color, 219,68,55), .16); color: var(--error-color, #db4437); }
.tools { display: flex; gap: 8px; align-items: center; margin-bottom: 12px; flex-wrap: wrap; }
.tabs button { font: inherit; font-size: 14px; padding: 6px 14px; border-radius: 16px; cursor: pointer;
  border: 1px solid var(--divider-color); background: none; color: var(--primary-text-color); }
.tabs button.on { background: var(--primary-color); border-color: var(--primary-color);
  color: var(--text-primary-color, white); }
input[type=search] { font: inherit; font-size: 14px; padding: 6px 12px; border-radius: 16px;
  border: 1px solid var(--divider-color); background: var(--card-background-color);
  color: var(--primary-text-color); min-width: 200px; flex: 1; max-width: 320px; }
.filter { font-size: 13px; color: var(--secondary-text-color); }
.filter button { font: inherit; border: none; background: none; color: var(--primary-color); cursor: pointer; }
.cols { display: grid; grid-template-columns: minmax(0, 1fr) 380px; gap: 16px; align-items: start; }
@container (max-width: 900px) { .cols { grid-template-columns: minmax(0, 1fr); } }
.card { background: var(--card-background-color); border-radius: var(--ha-card-border-radius, 12px);
  border: 1px solid var(--divider-color); overflow: hidden; }
.detail { position: sticky; top: calc(var(--header-height, 56px) + 16px); padding: 16px; }
.group { padding: 8px 16px; font-size: 13px; color: var(--secondary-text-color);
  background: var(--secondary-background-color); display: flex; gap: 8px; }
.group .floor { margin-left: auto; }
.row { display: grid; grid-template-columns: minmax(0, 1.1fr) minmax(0, 1.4fr) minmax(0, .9fr);
  gap: 12px; align-items: center; padding: 10px 16px; border-top: 1px solid var(--divider-color);
  cursor: pointer; font-size: 14px; }
.row:hover { background: var(--secondary-background-color); }
.row.sel { background: rgba(var(--rgb-primary-color, 3,169,244), .08); }
.row.wait { cursor: default; color: var(--secondary-text-color); }
.row .id, .muted { color: var(--secondary-text-color); font-size: 12px; }
.row .now { color: var(--secondary-text-color); font-size: 13px; text-align: right; }
@container (max-width: 600px) { .row { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
  .row .now { display: none; } }
.name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.stack { display: flex; flex-wrap: wrap; gap: 4px; }
.flag { color: var(--warning-color, #ffa600); }
.flag.bad { color: var(--error-color, #db4437); }
h2 { font-size: 18px; font-weight: 400; margin: 0 0 2px; }
h3 { font-size: 13px; font-weight: 500; margin: 16px 0 6px; color: var(--secondary-text-color);
  text-transform: none; }
.layer { border: 1px solid var(--divider-color); border-radius: 8px; padding: 8px 10px; margin-bottom: 6px;
  font-size: 14px; }
.layer.top { border-color: var(--primary-color); }
.layer .head { display: flex; gap: 8px; align-items: baseline; }
.layer .pri { font-variant-numeric: tabular-nums; color: var(--secondary-text-color); min-width: 22px; }
.layer .what { margin-left: auto; text-align: right; }
.layer .meta { font-size: 12px; color: var(--secondary-text-color); margin-top: 2px; }
.kv { display: grid; grid-template-columns: 110px minmax(0, 1fr); gap: 4px 8px; font-size: 14px; }
.kv div:nth-child(odd) { color: var(--secondary-text-color); }
table { width: 100%; border-collapse: collapse; font-size: 14px; }
th { text-align: left; font-weight: 500; font-size: 13px; color: var(--secondary-text-color);
  padding: 10px 16px; background: var(--secondary-background-color); }
td { padding: 10px 16px; border-top: 1px solid var(--divider-color); vertical-align: top; }
tr.click { cursor: pointer; } tr.click:hover td { background: var(--secondary-background-color); }
.empty { padding: 32px 16px; text-align: center; color: var(--secondary-text-color); }
.empty a, .detail a { color: var(--primary-color); }
`;

class LayersPanel extends HTMLElement {
  constructor() {
    super();
    this._data = null;
    this._tab = "lamps";
    this._selected = null;
    this._query = "";
    this._layerFilter = null;
    this._seen = new Map();
    this.attachShadow({ mode: "open" });
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) this._skeleton();
    if (this._menu) { this._menu.hass = hass; }
    if (!this._unsub && !this._subscribing) this._subscribe();
    if (this._statesChanged()) this._schedule();
  }

  set narrow(narrow) { this._narrow = narrow; if (this._menu) this._menu.narrow = narrow; }
  set panel(_panel) {}
  set route(_route) {}

  connectedCallback() {
    if (this._hass && !this._unsub) this._subscribe();
    this._timer = setInterval(() => this._tick(), 15000);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
    if (this._unsub) { this._unsub.then((u) => u()).catch(() => {}); this._unsub = null; }
  }

  _subscribe() {
    this._subscribing = true;
    this._unsub = this._hass.connection.subscribeMessage(
      (msg) => { this._data = msg; this._schedule(); },
      { type: "layers/subscribe" },
    );
    this._unsub.catch((err) => {
      this._unsub = null;
      this._error = err && err.message ? err.message : String(err);
      this._schedule();
    }).finally(() => { this._subscribing = false; });
  }

  // Only the entities on the page matter; `hass` changes on every state in the house.
  _statesChanged() {
    if (!this._data || !this._data.entities) return false;
    let changed = false;
    for (const eid of Object.keys(this._data.entities)) {
      const st = this._hass.states[eid];
      if (this._seen.get(eid) !== st) { this._seen.set(eid, st); changed = true; }
    }
    return changed;
  }

  _schedule() {
    if (this._raf) return;
    this._raf = requestAnimationFrame(() => { this._raf = null; this._render(); });
  }

  _skeleton() {
    this.shadowRoot.innerHTML = `<style>${CSS}</style>
      <div class="bar"><span id="menu"></span><h1>Layers</h1>
        <a href="${SETUP_PATH}" data-nav="${SETUP_PATH}">Change setup</a></div>
      <main>
        <div class="summary" id="summary"></div>
        <div class="tools">
          <span class="tabs"><button data-tab="lamps" class="on">Lamps</button>
            <button data-tab="layers">Layers in use</button></span>
          <input type="search" id="q" placeholder="Find a lamp or a layer">
          <span class="filter" id="filter"></span>
        </div>
        <div id="content"></div>
      </main>`;
    const menu = document.createElement("ha-menu-button");
    menu.hass = this._hass; menu.narrow = this._narrow;
    this.shadowRoot.getElementById("menu").appendChild(menu);
    this._menu = menu;
    this.shadowRoot.getElementById("q").addEventListener("input", (ev) => {
      this._query = ev.target.value.trim().toLowerCase(); this._render();
    });
    this.shadowRoot.addEventListener("click", (ev) => this._click(ev));
  }

  _click(ev) {
    const nav = ev.target.closest("[data-nav]");
    if (nav) {
      ev.preventDefault();
      history.pushState(null, "", nav.dataset.nav);
      window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
      return;
    }
    const tab = ev.target.closest("[data-tab]");
    if (tab) { this._tab = tab.dataset.tab; this._render(); return; }
    const layer = ev.target.closest("[data-layer]");
    if (layer) { this._layerFilter = layer.dataset.layer; this._tab = "lamps"; this._render(); return; }
    if (ev.target.closest("[data-clear-filter]")) { this._layerFilter = null; this._render(); return; }
    const row = ev.target.closest("[data-eid]");
    if (row) {
      this._selected = row.dataset.eid; this._render();
      // One column: the details are under the list, out of sight.
      const cols = this.shadowRoot.querySelector(".cols");
      if (cols && cols.getBoundingClientRect().width < 900) {
        this.shadowRoot.querySelector(".detail").scrollIntoView({ behavior: "smooth", block: "start" });
      }
    }
  }

  // ------------------------------------------------------------------ words

  _name(eid) {
    const e = this._data.entities[eid] || this._data.waiting[eid];
    if (e && e.name) return e.name;
    const st = this._hass.states[eid];
    return (st && st.attributes.friendly_name) || eid;
  }

  _level(priority) {
    const found = Object.entries(this._data.levels || {}).find(([, [lo, hi]]) => priority >= lo && priority <= hi);
    return found ? found[0] : "";
  }

  _unit() { return (this._hass.config.unit_system || {}).temperature || "°"; }

  _command(cmd, domain) {
    if (!cmd) return "nothing";
    if (domain === "climate") {
      const parts = [];
      if (cmd.hvac_mode) parts.push(cmd.hvac_mode === "off" ? "Off" : cmd.hvac_mode);
      if (cmd.temperature != null) parts.push(`${cmd.temperature} ${this._unit()}`);
      if (cmd.preset) parts.push(cmd.preset);
      if (cmd.offset != null) parts.push(`${cmd.offset > 0 ? "+" : ""}${cmd.offset} ${this._unit()}`);
      return parts.join(", ") || "keeps what is below";
    }
    if (cmd.state === "off") return "Off";
    const parts = [];
    if (cmd.state === "on") parts.push("On");
    if (cmd.brightness != null) parts.push(`${Math.round((cmd.brightness / 255) * 100)} %`);
    if (cmd.color) {
      const [key, value] = Object.entries(cmd.color)[0];
      if (key === "color_temp_kelvin") parts.push(`${Math.round(value)} K`);
      else if (key === "hs_color") parts.push(`hue ${Math.round(value[0])}°, ${Math.round(value[1])} %`);
      else if (key === "xy_color") parts.push(`xy ${value.map((v) => v.toFixed(3)).join(", ")}`);
      else if (key === "rgb_color") parts.push(`rgb ${value.map(Math.round).join(", ")}`);
    }
    return parts.join(", ") || "keeps what is below";
  }

  _now(eid, domain) {
    const st = this._hass.states[eid];
    if (!st) return "not there";
    if (st.state === "unavailable" || st.state === "unknown") return st.state;
    if (domain === "climate") {
      const a = st.attributes; const parts = [st.state];
      if (a.temperature != null) parts.push(`${a.temperature} ${this._unit()}`);
      if (a.current_temperature != null) parts.push(`room ${a.current_temperature} ${this._unit()}`);
      return parts.join(", ");
    }
    if (st.state !== "on") return st.state === "off" ? "Off" : st.state;
    const a = st.attributes; const parts = ["On"];
    if (a.brightness != null) parts.push(`${Math.round((a.brightness / 255) * 100)} %`);
    if (a.color_mode === "color_temp" && a.color_temp_kelvin) parts.push(`${a.color_temp_kelvin} K`);
    else if (a.xy_color && !["brightness", "onoff", "white"].includes(a.color_mode))
      parts.push(`xy ${a.xy_color.map((v) => Number(v).toFixed(3)).join(", ")}`);
    return parts.join(", ");
  }

  _ago(iso) {
    const s = Math.round((Date.now() - Date.parse(iso)) / 1000);
    if (s < 60) return "just now";
    if (s < 3600) return `${Math.round(s / 60)} min ago`;
    if (s < 86400) return `${Math.round(s / 3600)} h ago`;
    return new Date(iso).toLocaleString();
  }

  _left(iso) {
    const s = Math.round((Date.parse(iso) - Date.now()) / 1000);
    if (s <= 0) return "running out";
    if (s < 60) return `${s} s left`;
    if (s < 3600) return `${Math.round(s / 60)} min left`;
    const h = Math.floor(s / 3600); const m = Math.round((s % 3600) / 60);
    return s < 86400 ? `${h} h ${m} min left` : `until ${new Date(iso).toLocaleString()}`;
  }

  _via(v) {
    const c = this._data.choice;
    const find = (list) => (list.find((i) => i.id === v.id) || { name: v.id }).name;
    if (v.kind === "area") return `area ${find(c.areas)}`;
    if (v.kind === "floor") return `floor ${find(c.floors)}`;
    if (v.kind === "label") return `label ${find(c.labels)}`;
    if (v.kind === "group") return `group ${this._name(v.id)}`;
    if (v.kind === "as_one") return "a group, managed as one light";
    return "picked by hand";
  }

  _flags(eid, e) {
    const out = [];
    if (this._data.failed.includes(eid)) out.push(["Failed: it never reported Layers' command.", "bad"]);
    if (!e.available) out.push(["Unavailable.", ""]);
    if (e.pending || e.rendering) out.push(["Sending its command.", ""]);
    if (e.diverged === "unsynced" && !this._data.apply) {
      out.push(["Watch only: Apply is off, so Layers doesn't send this lamp what it wants.", ""]);
    } else if (e.diverged && DIVERGED[e.diverged]) out.push([DIVERGED[e.diverged], ""]);
    if (e.untrusted) out.push(["Its reports aren't trusted until it reports a command Layers sent.", ""]);
    return out;
  }

  // ------------------------------------------------------------------ render

  _render() {
    const root = this.shadowRoot;
    if (!root.getElementById("content")) return;
    for (const b of root.querySelectorAll("[data-tab]")) b.classList.toggle("on", b.dataset.tab === this._tab);
    const content = root.getElementById("content");
    const filter = root.getElementById("filter");
    filter.innerHTML = this._layerFilter && this._tab === "lamps"
      ? `Lamps with layer <b>${esc(this._layerFilter)}</b> <button data-clear-filter>Show all</button>` : "";
    if (this._error) { content.innerHTML = `<div class="card empty">${esc(this._error)}</div>`; return; }
    const d = this._data;
    if (!d) { content.innerHTML = `<div class="card empty">Loading…</div>`; return; }
    if (!d.loaded) {
      root.getElementById("summary").innerHTML = "";
      content.innerHTML = `<div class="card empty">Layers isn't loaded.
        <a href="${SETUP_PATH}" data-nav="${SETUP_PATH}">Open its setup</a>.</div>`;
      return;
    }
    root.getElementById("summary").innerHTML = this._summary();
    content.innerHTML = this._tab === "layers" ? this._layersView() : this._lampsView();
  }

  _summary() {
    const d = this._data; const c = d.counts;
    const [label, kind] = STATUS[d.status] || [d.status, ""];
    const status = d.status === "failed" ? `${d.failed.length} failed` : label;
    const parts = [`<span class="chip ${kind}">${esc(status)}</span>`,
      `<span>${c.lamps} lamp${c.lamps === 1 ? "" : "s"}${c.thermostats ? ` · ${c.thermostats} thermostat${c.thermostats === 1 ? "" : "s"}` : ""}</span>`,
      `<span>${c.layered} holding a layer</span>`];
    if (c.thermostats && d.apply && !d.apply_climate) parts.push(`<span class="chip warn">Climate Apply is off</span>`);
    if (c.waiting) parts.push(`<span class="chip warn">${c.waiting} not managed yet</span>`);
    return parts.join("");
  }

  _matches(eid, e) {
    if (this._layerFilter && !(e.layers || []).some((l) => l.id === this._layerFilter)) return false;
    if (!this._query) return true;
    const hay = [eid, e.name, ...(e.layers || []).map((l) => l.id)].join(" ").toLowerCase();
    return hay.includes(this._query);
  }

  _lampsView() {
    const d = this._data;
    const ids = Object.keys(d.entities);
    if (!ids.length && !Object.keys(d.waiting).length) {
      return `<div class="card empty">Layers manages nothing yet.
        <a href="${SETUP_PATH}" data-nav="${SETUP_PATH}">Choose lamps</a>.</div>`;
    }
    const groups = [...d.areas.map((a) => ({ ...a, rows: [] })), { id: null, name: "No area", rows: [] }];
    const byId = new Map(groups.map((g) => [g.id, g]));
    const place = (eid, e, waiting) => {
      if (!this._matches(eid, e)) return;
      (byId.get(e.area) || byId.get(null)).rows.push([eid, e, waiting]);
    };
    for (const eid of ids) place(eid, d.entities[eid], false);
    if (!this._layerFilter) for (const [eid, e] of Object.entries(d.waiting)) place(eid, { ...e, layers: [] }, true);
    if (this._selected && !d.entities[this._selected]) this._selected = null;
    let list = "";
    for (const g of groups) {
      if (!g.rows.length) continue;
      g.rows.sort((a, b) => a[2] - b[2] || a[1].name.localeCompare(b[1].name));
      list += `<div class="group"><span>${esc(g.name)}</span>${g.floor ? `<span class="floor">${esc(g.floor)}</span>` : ""}</div>`;
      list += g.rows.map(([eid, e, waiting]) => (waiting ? this._waitRow(eid, e) : this._row(eid, e))).join("");
    }
    if (!list) list = `<div class="empty">Nothing matches.</div>`;
    return `<div class="cols"><div class="card">${list}</div>
      <div class="card detail">${this._detail()}</div></div>`;
  }

  _row(eid, e) {
    const top = [...e.layers].reverse();
    const chips = top.map((l) => `<span class="chip ${l.id === e.active ? "top" : ""}">${esc(l.id)} ${l.priority}</span>`).join("");
    const base = `<span class="chip ${e.active ? "" : "top"}">base</span>`;
    const flags = this._flags(eid, e);
    const flag = flags.length ? ` <span class="flag ${flags.some((f) => f[1] === "bad") ? "bad" : ""}" title="${esc(flags.map((f) => f[0]).join(" "))}">●</span>` : "";
    return `<div class="row ${this._selected === eid ? "sel" : ""}" data-eid="${esc(eid)}">
      <div class="name">${esc(e.name)}${flag}<div class="id">${esc(eid)}</div></div>
      <div class="stack">${chips}${base}</div>
      <div class="now">${esc(this._now(eid, e.domain))}</div></div>`;
  }

  _waitRow(eid, e) {
    const why = e.via.length ? e.via.map((v) => this._via(v)).join(", ") : "your choice";
    return `<div class="row wait"><div class="name">${esc(e.name)}<div class="id">${esc(eid)}</div></div>
      <div>Not managed yet: ${esc(why)} brings it. Save the Lamps page in
        <a href="${SETUP_PATH}" data-nav="${SETUP_PATH}">setup</a> to add it.</div>
      <div class="now">${esc(this._now(eid, e.domain))}</div></div>`;
  }

  _detail() {
    const d = this._data; const eid = this._selected;
    if (!eid) return `<div class="muted">Choose a lamp to see its layers, what it shows and why.</div>`;
    const e = d.entities[eid];
    const layers = [...e.layers].reverse().map((l) => {
      const meta = [this._level(l.priority), l.mode !== "set" ? l.mode : null, l.strength && l.strength !== "soft" ? l.strength : null,
        l.owner ? `by ${l.owner}` : null, l.source ? `follows ${this._name(l.source)}` : null,
        l.manual_until ? "a person's change holds it" : null].filter(Boolean);
      const left = l.expires_at ? `<span data-expires="${esc(l.expires_at)}">${esc(this._left(l.expires_at))}</span>` : "";
      return `<div class="layer ${l.id === e.active ? "top" : ""}"><div class="head">
          <span class="pri">${l.priority}</span><b>${esc(l.id)}</b>
          <span class="what">${esc(this._command(l.command, e.domain))}</span></div>
        <div class="meta">${esc(meta.join(" · "))}${meta.length && left ? " · " : ""}${left}
          ${l.set_at ? ` · set ${esc(this._ago(l.set_at))}` : ""}</div></div>`;
    }).join("");
    const base = `<div class="layer ${e.active ? "" : "top"}"><div class="head"><span class="pri">0</span><b>base</b>
      <span class="what">${esc(this._command(e.base, e.domain))}</span></div></div>`;
    const ext = e.last_external;
    const lastHand = ext ? `${esc(SOURCE[ext.source] || ext.source)}, ${esc(this._ago(ext.at))}: ${esc(POLICY_SHORT[ext.policy] || ext.policy)}${ext.dropped && ext.dropped.length ? `, dropped ${esc(ext.dropped.join(", "))}` : ""}` : "not since Layers started managing it";
    const usual = e.policy === d.default_policy || e.domain === "climate";
    const flags = this._flags(eid, e).map((f) => `<div class="flag ${f[1]}">${esc(f[0])}</div>`).join("");
    return `<h2>${esc(e.name)}</h2><div class="muted">${esc(eid)}</div>
      ${flags ? `<h3>Needs a look</h3>${flags}` : ""}
      <div class="kv" style="margin-top:12px">
        <div>Layers wants</div><div>${esc(this._command(e.effective, e.domain))}</div>
        <div>It shows</div><div>${esc(this._now(eid, e.domain))}</div>
      </div>
      <h3>Layers, top first</h3>${layers}${base}
      <h3>When someone changes it</h3>
      <div class="kv">
        <div>Then</div><div>${esc(POLICY[e.policy] || e.policy)}${usual ? "" : " (this lamp only)"}</div>
        <div>Last time</div><div>${lastHand}</div>
      </div>
      <h3>Why it's managed</h3>
      <div>${esc(e.via.length ? e.via.map((v) => this._via(v)).join("; ") : "picked by hand")}</div>`;
  }

  _layersView() {
    const d = this._data;
    const rows = d.layers.filter((l) => !this._query || l.id.includes(this._query)).map((l) => `
      <tr class="click" data-layer="${esc(l.id)}"><td><b>${esc(l.id)}</b></td>
        <td>${l.priorities.join(", ")} <span class="muted">${esc([...new Set(l.priorities.map((p) => this._level(p)))].join(", "))}</span></td>
        <td>${l.entities.length} lamp${l.entities.length === 1 ? "" : "s"}, on top on ${l.active_on.length}</td>
        <td>${esc(l.strengths.join(", "))}</td>
        <td>${esc(l.owners.join(", ") || "–")}</td></tr>`).join("");
    if (!rows) return `<div class="card empty">${d.layers.length ? "Nothing matches." : "No lamp holds a layer right now."}</div>`;
    return `<div class="card"><table><thead><tr><th>Layer</th><th>Priority</th><th>Lamps</th>
      <th>Strength</th><th>Set by</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  }

  _tick() {
    for (const el of this.shadowRoot.querySelectorAll("[data-expires]")) el.textContent = this._left(el.dataset.expires);
  }
}

customElements.define("layers-panel", LayersPanel);
