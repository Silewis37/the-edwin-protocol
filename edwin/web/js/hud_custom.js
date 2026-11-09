// HUD customizer: colours, font, size, density, background, reactor style, layout, which panels show and in what
// order, and the quick-action buttons. Saved for everyone, for one person (their HUD follows them), or just this
// device. Edwin can change it too ("Edwin, make the HUD red").
import { $, $$, h, api, toast } from "./ui.js";
import { setReactorTheme } from "./reactor.js";
import { initWidgets, syncWidgets, catalog, loadModes, setModeListener, openModeEditor, setBaseTheme } from "./widgets_ui.js";

export const DEFAULT_QUICK = [
  { label: "Briefing", say: "Read me my morning brief." },
  { label: "Weather", say: "What's the weather looking like?" },
  { label: "Situation report", say: "Engage the situation report protocol." },
  { label: "Diagnostics", say: "Run diagnostics." },
  { label: "Headlines", say: "Give me the top headlines." },
];
export const THEMES = {
  arc: { label: "Arc", accent: "#8FE3FF", core: "#E8FBFF" },
  hotrod: { label: "Hot rod", accent: "#FF6B4A", core: "#FFD9A0" },
  friday: { label: "Friday", accent: "#B79CFF", core: "#F1EAFF" },
  emerald: { label: "Emerald", accent: "#5CF2B0", core: "#E6FFF4" },
  amber: { label: "Amber", accent: "#FFB547", core: "#FFF1D6" },
  ocean: { label: "Ocean", accent: "#4DA8FF", core: "#DDEEFF" },
  ghost: { label: "Ghost", accent: "#DCE6EE", core: "#FFFFFF" },
};
export const FONTS = {
  saira: { label: "Saira (default)", css: '"Saira", "Segoe UI", system-ui, sans-serif' },
  rajdhani: { label: "Rajdhani", css: '"Rajdhani", "Saira", system-ui, sans-serif', g: "Rajdhani:wght@400;500;600;700" },
  orbitron: { label: "Orbitron (wide)", css: '"Orbitron", "Saira", system-ui, sans-serif', g: "Orbitron:wght@400;500;600;700" },
  exo: { label: "Exo 2", css: '"Exo 2", "Saira", system-ui, sans-serif', g: "Exo+2:wght@300..700" },
  oxanium: { label: "Oxanium", css: '"Oxanium", "Saira", system-ui, sans-serif', g: "Oxanium:wght@300..700" },
  system: { label: "System", css: 'system-ui, "Segoe UI", -apple-system, sans-serif' },
};
export const PANELS = {
  rail: [["panel-systems", "Systems"], ["panel-presence", "Presence"], ["panel-contacts", "Contacts"], ["panel-power", "Power"],
    ["panel-tracking", "Tracking"], ["panel-upcoming", "Coming up"]],
  deck: [["tile-brief", "Morning brief"], ["tile-monitor", "System monitor"], ["tile-timeline", "Today"],
    ["tile-memory", "Memory & activity"], ["tile-map", "Locations map"], ["tile-auto", "Automations"]],
};
export const DEFAULTS = {
  theme: "arc", accent: THEMES.arc.accent, core: THEMES.arc.core, font: "saira", zoom: 1, density: "comfortable",
  background: "grid", glow: 1, reactor: "rings", reactorSize: "m", layout: "classic", clock: "auto",
  showQuick: true, quick: DEFAULT_QUICK, hidden: [], order: { rail: [], deck: [] },
  showModes: true, showAgents: true, widgets: [],
};
let modeOverride = null;              // the active mode's reactor colours (Coding = green, Business = gold…)
let CAT = [];
const wLabel = (w) => { const c = CAT.find((x) => x.type === w.type); return (c?.label || w.type) + (w.args && Object.values(w.args).some(Boolean) ? ` (${Object.values(w.args).filter(Boolean).join(", ").slice(0, 24)})` : ""); };
export function panelsOf(c) {
  return { rail: PANELS.rail, deck: [...PANELS.deck, ...(c.widgets || []).map((w) => [w.id, wLabel(w)])] };
}

let C = null;
let saved = { ...DEFAULTS };        // what's in effect (from the server or this device)
let scope = "default";              // where it came from: default | person | device
let lastLoad = null;

const clone = (o) => JSON.parse(JSON.stringify(o));
const rgb = (hex) => { const m = /^#?([0-9a-f]{6})$/i.exec(hex || ""); if (!m) return null; const n = parseInt(m[1], 16); return [n >> 16, (n >> 8) & 255, n & 255]; };
const LSget = (k) => { try { return JSON.parse(localStorage.getItem("edwin.hud." + k)); } catch { return null; } };
const LSset = (k, v) => { try { v == null ? localStorage.removeItem("edwin.hud." + k) : localStorage.setItem("edwin.hud." + k, JSON.stringify(v)); } catch {} };
export const getHud = () => saved;

export function normalize(c) {
  const o = { ...clone(DEFAULTS), ...(c || {}) };
  o.order = { rail: [], deck: [], ...(o.order || {}) };
  o.hidden = Array.isArray(o.hidden) ? o.hidden : [];
  o.widgets = Array.isArray(o.widgets) ? o.widgets.filter((w) => w && w.id && w.type) : [];
  o.quick = Array.isArray(o.quick) ? o.quick.filter((q) => q && q.label && q.say).slice(0, 12) : clone(DEFAULT_QUICK);
  o.zoom = Math.min(1.4, Math.max(0.8, +o.zoom || 1));
  o.glow = Math.min(1.5, Math.max(0, +o.glow));
  if (!Number.isFinite(o.glow)) o.glow = 1;
  if (!rgb(o.accent)) o.accent = THEMES.arc.accent;
  if (!rgb(o.core)) o.core = THEMES.arc.core;
  if (!FONTS[o.font]) o.font = "saira";
  return o;
}

// ── apply ─────────────────────────────────────────────────────────
const loadedFonts = new Set();
export function apply(cfg) {
  const c = normalize(cfg);
  const root = document.documentElement.style, b = document.body.classList;
  const mo = modeOverride && rgb(modeOverride.color) ? modeOverride : null;
  const accentHex = mo ? mo.color : c.accent, coreHex = mo && rgb(mo.core) ? mo.core : c.core;
  const a = rgb(accentHex), k = rgb(coreHex);
  root.setProperty("--ice", accentHex);
  root.setProperty("--ice-rgb", a.join(", "));
  root.setProperty("--arc", coreHex);
  root.setProperty("--hud-zoom", String(c.zoom));
  root.setProperty("--glow", String(c.glow));
  const f = FONTS[c.font];
  if (f.g && !loadedFonts.has(c.font)) {
    loadedFonts.add(c.font);
    document.head.append(h("link", { rel: "stylesheet", href: `https://fonts.googleapis.com/css2?family=${f.g}&display=swap` }));
  }
  root.setProperty("--font", f.css);
  for (const x of ["no-agents", "no-modes", "bg-plain", "bg-glow", "bg-scan", "dense", "glow-off", "no-quick", "reactor-s", "reactor-l", "reactor-hidden", "layout-mirror", "layout-focus"]) b.remove(x);
  if (c.background !== "grid") b.add(`bg-${c.background}`);
  if (c.density === "compact") b.add("dense");
  if (c.glow === 0) b.add("glow-off");
  if (!c.showQuick) b.add("no-quick");
  if (!c.showModes) b.add("no-modes");
  if (!c.showAgents) b.add("no-agents");
  setBaseTheme({ ice: rgb(c.accent), arc: rgb(c.core), style: c.reactor });
  if (c.reactorSize === "s") b.add("reactor-s");
  if (c.reactorSize === "l") b.add("reactor-l");
  if (c.reactorSize === "hidden") b.add("reactor-hidden");
  if (c.layout !== "classic") b.add(`layout-${c.layout}`);
  setReactorTheme({ ice: a, arc: k, style: (mo && mo.reactor) || c.reactor, glow: c.glow });
  syncWidgets(c.widgets);
  for (const [where, list] of Object.entries(panelsOf(c))) {
    const pos = new Map((c.order[where] || []).map((id, i) => [id, i]));
    list.forEach(([id], i) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.style.order = String(pos.has(id) ? pos.get(id) : 100 + i);
      el.classList.toggle("hud-off", c.hidden.includes(id));
    });
  }
  C?.renderQuick?.(c.quick);
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", "#03080F");
  return c;
}

// ── load / save ───────────────────────────────────────────────────
export async function initHud(ctx) {
  C = ctx;
  initWidgets(ctx);
  setModeListener((m) => { modeOverride = m; apply($(".hudc") ? currentDraft || saved : saved); });
  catalog().then((c) => { CAT = c; });
  loadModes();
  const early = LSget("last");                       // paint the last look straight away (no flash of blue)
  if (early) apply(early);
  await reloadHud();
}
let currentDraft = null;
export async function reloadHud() {
  loadModes();
  let d = {};
  try { d = await api(`/api/hud?person=${encodeURIComponent(C?.profile?.() || "")}`); } catch {}
  lastLoad = d;
  const dev = LSget("device");
  scope = dev ? "device" : d.person_config ? "person" : "default";
  saved = normalize(dev || d.config || {});
  apply(saved);
  LSset("last", saved);
}
async function save(cfg, where) {
  const c = normalize(cfg);
  if (where === "device") { LSset("device", c); }
  else {
    LSset("device", null);
    const r = await api("/api/hud", { method: "POST", body: { scope: where, person: C?.profile?.() || "", config: c } });
    if (!r.ok) { toast("Couldn't save the HUD", r.error || "", "high"); return false; }
  }
  saved = c; scope = where;
  LSset("last", c);
  apply(c);
  return true;
}
async function reset(where) {
  if (where === "device") LSset("device", null);
  else await api("/api/hud", { method: "POST", body: { scope: where, person: C?.profile?.() || "", reset: true } });
  await reloadHud();
}

// ── arrange mode (drag panels on the HUD itself) ─────────────────
function arrange(draft, done) {
  document.body.classList.add("arranging");
  const before = clone(draft);
  const tools = [];
  let dragging = null;
  const syncOrder = (where) => {
    const box = where === "rail" ? $("#pane-rail") : $("#deck");
    draft.order[where] = [...box.children].filter((el) => panelsOf(draft)[where].some(([id]) => id === el.id))
      .sort((x, y) => (+x.style.order || 0) - (+y.style.order || 0)).map((el) => el.id);
  };
  const move = (el, where, dir) => {
    syncOrder(where);
    const list = draft.order[where], i = list.indexOf(el.id), j = i + dir;
    if (i < 0 || j < 0 || j >= list.length) return;
    [list[i], list[j]] = [list[j], list[i]];
    apply(draft);
  };
  for (const where of ["rail", "deck"]) {
    syncOrder(where);
    for (const [id, label] of panelsOf(draft)[where]) {
      const el = document.getElementById(id);
      if (!el) continue;
      el.dataset.wasHidden = el.hidden ? "1" : "";
      el.hidden = false;                              // show empty panels too so they can be placed
      el.draggable = true;
      const eye = h("button", { type: "button", title: "Show / hide", "aria-label": `Show or hide ${label}`, onclick: (e) => {
        e.stopPropagation();
        draft.hidden = draft.hidden.includes(id) ? draft.hidden.filter((x) => x !== id) : [...draft.hidden, id];
        apply(draft); } }, "👁");
      const t = h("div", { class: "arr-tools" },
        h("button", { type: "button", title: "Move up / left", "aria-label": `Move ${label} earlier`, onclick: (e) => { e.stopPropagation(); move(el, where, -1); } }, "↑"),
        h("button", { type: "button", title: "Move down / right", "aria-label": `Move ${label} later`, onclick: (e) => { e.stopPropagation(); move(el, where, 1); } }, "↓"), eye);
      el.append(t); tools.push(t);
      el.ondragstart = (e) => { dragging = el; e.dataTransfer.effectAllowed = "move"; };
      el.ondragover = (e) => { if (dragging && dragging.parentElement === el.parentElement) { e.preventDefault(); el.classList.add("drag-over"); } };
      el.ondragleave = () => el.classList.remove("drag-over");
      el.ondrop = (e) => {
        e.preventDefault(); el.classList.remove("drag-over");
        if (!dragging || dragging === el) return;
        syncOrder(where);
        const list = draft.order[where].filter((x) => x !== dragging.id);
        list.splice(list.indexOf(el.id), 0, dragging.id);
        draft.order[where] = list;
        apply(draft);
      };
    }
  }
  const finish = (keep) => {
    document.body.classList.remove("arranging");
    tools.forEach((t) => t.remove());
    for (const [where, list] of Object.entries(panelsOf(draft))) for (const [id] of list) {
      const el = document.getElementById(id);
      if (!el) continue;
      el.draggable = false; el.ondragstart = el.ondragover = el.ondragleave = el.ondrop = null;
      if (el.dataset.wasHidden) el.hidden = true;
    }
    bar.remove();
    if (!keep) { Object.assign(draft, before); apply(draft); }
    done(keep);
  };
  const bar = h("div", { class: "arrange-bar", role: "toolbar", "aria-label": "Arrange panels" },
    h("span", {}, "Drag panels to move them · ↑ ↓ to nudge · 👁 to hide"),
    h("button", { class: "btn small primary", onclick: () => finish(true) }, "Done"),
    h("button", { class: "btn small", onclick: () => finish(false) }, "Cancel"));
  document.body.append(bar);
}

// ── the customizer drawer ─────────────────────────────────────────
export function openHudEditor(initial) {
  $(".hudc")?.remove();
  const draft = clone(initial || saved);
  currentDraft = draft;
  const person = C?.profile?.() || "";
  let where = scope;
  const live = () => apply(draft);
  const box = h("aside", { class: "hudc", role: "dialog", "aria-label": "Customize the HUD" });
  const seg = (key, opts, after) => h("div", { class: "seg", role: "group" }, ...opts.map(([v, l]) => h("button", {
    type: "button", class: draft[key] === v ? "on" : "", "aria-pressed": String(draft[key] === v),
    onclick: (e) => { draft[key] = v; [...e.target.parentElement.children].forEach((b) => { b.classList.toggle("on", b === e.target); b.setAttribute("aria-pressed", String(b === e.target)); }); live(); after?.(); } }, l)));
  const accent = h("input", { type: "color", value: draft.accent, "aria-label": "Accent colour", oninput: (e) => { draft.accent = e.target.value; draft.theme = "custom"; markTheme(); live(); } });
  const core = h("input", { type: "color", value: draft.core, "aria-label": "Core colour", oninput: (e) => { draft.core = e.target.value; draft.theme = "custom"; markTheme(); live(); } });
  const sw = h("div", { class: "swatches" }, ...Object.entries(THEMES).map(([id, t]) => h("button", {
    type: "button", class: "swatch", "data-id": id, style: `color:${t.accent}`,
    onclick: () => { Object.assign(draft, { theme: id, accent: t.accent, core: t.core }); accent.value = t.accent; core.value = t.core; markTheme(); live(); } },
    h("i", { style: `background:radial-gradient(circle at 35% 35%, ${t.core}, ${t.accent} 60%)` }), t.label)),
    h("button", { type: "button", class: "swatch", "data-id": "custom", style: `color:${draft.accent}`, onclick: () => accent.click() },
      h("i", { style: "background:conic-gradient(#FF6B4A,#FFB547,#5CF2B0,#4DA8FF,#B79CFF,#FF6B4A)" }), "Custom"));
  function markTheme() { $$(".swatch", sw).forEach((b) => b.classList.toggle("on", b.dataset.id === draft.theme)); }
  markTheme();
  const font = h("select", { "aria-label": "Font", onchange: (e) => { draft.font = e.target.value; live(); } },
    ...Object.entries(FONTS).map(([id, f]) => h("option", { value: id, selected: draft.font === id }, f.label)));
  const zoomOut = h("span", {}, `${Math.round(draft.zoom * 100)}%`);
  const zoom = h("input", { type: "range", min: 80, max: 140, step: 5, value: Math.round(draft.zoom * 100), "aria-label": "Text and panel size",
    oninput: (e) => { draft.zoom = e.target.value / 100; zoomOut.textContent = `${e.target.value}%`; }, onchange: live });
  const glow = h("input", { type: "range", min: 0, max: 150, step: 10, value: Math.round(draft.glow * 100), "aria-label": "Glow",
    oninput: (e) => { draft.glow = e.target.value / 100; live(); } });
  const panelList = h("div", { class: "panel-list" });
  const drawPanels = () => {
    panelList.innerHTML = "";
    for (const [where_, list] of Object.entries(panelsOf(draft))) {
      const ord = new Map((draft.order[where_] || []).map((id, i) => [id, i]));
      const sorted = [...list].sort((a, b) => (ord.get(a[0]) ?? 100 + list.indexOf(a)) - (ord.get(b[0]) ?? 100 + list.indexOf(b)));
      panelList.append(h("div", { class: "tiny" }, where_ === "rail" ? "Status column" : "Centre tiles"));
      sorted.forEach(([id, label], i) => {
        const off = draft.hidden.includes(id);
        const mv = (d) => { const ids = sorted.map((x) => x[0]); const j = i + d; if (j < 0 || j >= ids.length) return; [ids[i], ids[j]] = [ids[j], ids[i]]; draft.order[where_] = ids; live(); drawPanels(); };
        panelList.append(h("div", { class: "pl" + (off ? " off" : "") },
          h("input", { type: "checkbox", checked: !off, "aria-label": `Show ${label}`, onchange: (e) => { draft.hidden = e.target.checked ? draft.hidden.filter((x) => x !== id) : [...draft.hidden, id]; live(); drawPanels(); } }),
          h("span", {}, label),
          h("button", { type: "button", "aria-label": `Move ${label} up`, onclick: () => mv(-1) }, "↑"),
          h("button", { type: "button", "aria-label": `Move ${label} down`, onclick: () => mv(1) }, "↓")));
      });
    }
  };
  drawPanels();
  const qa = h("div", { class: "panel-list" });
  const drawQuick = () => {
    qa.innerHTML = "";
    draft.quick.forEach((q, i) => {
      const l = h("input", { type: "text", value: q.label, placeholder: "Button", "aria-label": "Button label", oninput: (e) => { q.label = e.target.value; } , onchange: live });
      const s = h("input", { type: "text", value: q.say, placeholder: "What it says to Edwin", "aria-label": "What the button asks", oninput: (e) => { q.say = e.target.value; }, onchange: live });
      qa.append(h("div", { class: "qa-row" }, l, s, h("button", { class: "btn small", type: "button", "aria-label": "Remove button", onclick: () => { draft.quick.splice(i, 1); drawQuick(); live(); } }, "×")));
    });
    if (draft.quick.length < 12) qa.append(h("button", { class: "btn small", type: "button", onclick: () => { draft.quick.push({ label: "", say: "" }); drawQuick(); } }, "+ Add a button"));
  };
  drawQuick();
  const json = h("textarea", { rows: 5, style: "width:100%;font-family:ui-monospace,monospace;font-size:12px", "aria-label": "HUD settings as text" });
  const whereSel = h("select", { "aria-label": "Save for", onchange: (e) => { where = e.target.value; } },
    h("option", { value: "default", selected: where === "default" }, "Everyone (the default look)"),
    person ? h("option", { value: "person", selected: where === "person" }, `Just ${person} (follows them to any device)`) : null,
    h("option", { value: "device", selected: where === "device" }, "Only this device"));
  const close = () => { box.remove(); currentDraft = null; };
  // widgets
  const wl = h("div", { class: "panel-list" });
  const drawWidgets = async () => {
    CAT = await catalog();
    wl.innerHTML = "";
    for (const w of draft.widgets) {
      const c = CAT.find((x) => x.type === w.type) || { label: w.type, opts: [] };
      w.args = w.args || {};
      wl.append(h("div", { class: "w-ed" },
        h("div", { class: "row", style: "justify-content:space-between" }, h("b", {}, c.label),
          h("button", { class: "btn small", type: "button", "aria-label": `Remove ${c.label}`, onclick: () => { draft.widgets = draft.widgets.filter((x) => x !== w); live(); drawWidgets(); drawPanels(); } }, "Remove")),
        ...c.opts.map(([k, lab, ph]) => h("label", {}, lab, h("input", { type: "text", value: w.args[k] || "", placeholder: ph || "", onchange: (e) => { w.args[k] = e.target.value.trim(); live(); drawPanels(); } }))),
        c.available ? null : h("span", { class: "tiny" }, `Needs ${c.integration_name || "setup"} (Settings → Integrations)`)));
    }
    wl.append(h("div", { class: "w-add" }, ...CAT.map((c) => h("button", {
      type: "button", class: "btn small" + (c.available ? "" : " dim"), title: c.available ? `Add the ${c.label} widget` : `Add it — then set up ${c.integration_name}`,
      onclick: () => { let n = 1, id = `w-${c.type}`; while (draft.widgets.some((x) => x.id === id)) { n++; id = `w-${c.type}-${n}`; }
        draft.widgets.push({ id, type: c.type, args: Object.fromEntries((c.opts || []).filter((o) => o[2]).map((o) => [o[0], o[2]])) });
        live(); drawWidgets(); drawPanels(); } }, "+ " + c.label))));
  };
  drawWidgets();
  box.append(
    h("h2", {}, "Customize the HUD", h("button", { class: "icon-btn small", style: "margin-left:auto", "aria-label": "Close without saving", onclick: () => { apply(saved); close(); } }, "×")),
    h("label", {}, "Save for", whereSel),
    h("h3", {}, "Colour"), sw,
    h("div", { class: "row", style: "gap:14px" }, h("label", {}, "Accent", accent), h("label", {}, "Core", core)),
    h("label", {}, h("span", {}, "Glow"), glow),
    h("label", {}, "Background", seg("background", [["grid", "Grid"], ["glow", "Glow"], ["scan", "Scanlines"], ["plain", "Plain"]])),
    h("h3", {}, "Text"),
    h("label", {}, "Font", font),
    h("label", {}, h("span", { class: "row", style: "justify-content:space-between" }, "Size", zoomOut), zoom),
    h("label", {}, "Density", seg("density", [["comfortable", "Comfortable"], ["compact", "Compact"]])),
    h("label", {}, "Clock", seg("clock", [["auto", "Automatic"], ["12", "12-hour"], ["24", "24-hour"]])),
    h("h3", {}, "Reactor"),
    h("label", {}, "Style", seg("reactor", [["rings", "Arc reactor"], ["minimal", "Minimal"], ["orb", "Orb"]])),
    h("label", {}, "Size", seg("reactorSize", [["s", "Small"], ["m", "Medium"], ["l", "Large"], ["hidden", "Hidden"]])),
    h("h3", {}, "Layout"),
    h("label", {}, "Columns (computer screens)", seg("layout", [["classic", "Status · centre · chat"], ["mirror", "Mirrored"], ["focus", "No status column"]])),
    h("div", { class: "row", style: "gap:8px;flex-wrap:wrap" }, h("button", { class: "btn small primary", type: "button", onclick: () => { box.hidden = true; arrange(draft, () => { box.hidden = false; drawPanels(); }); } }, "Arrange on the HUD…")),
    panelList,
    h("h3", {}, "Widgets"),
    h("p", { class: "tiny", style: "margin:0" }, "Tiles for your integrations. Greyed ones need setting up first. Reorder them under Layout."),
    wl,
    h("h3", {}, "Modes"),
    h("label", { class: "switch", style: "display:flex;gap:8px;align-items:center" }, h("input", { type: "checkbox", checked: draft.showModes, onchange: (e) => { draft.showModes = e.target.checked; live(); } }), "Show mode chips under the reactor"),
    h("label", { class: "switch", style: "display:flex;gap:8px;align-items:center" }, h("input", { type: "checkbox", checked: draft.showAgents, onchange: (e) => { draft.showAgents = e.target.checked; live(); } }), "Show my 3 most recent agents around the reactor"),
    h("button", { class: "btn small", type: "button", onclick: () => openModeEditor() }, "Create and edit modes & agent names…"),
    h("h3", {}, "Quick buttons"),
    h("label", { class: "switch", style: "display:flex;gap:8px;align-items:center" }, h("input", { type: "checkbox", checked: draft.showQuick, onchange: (e) => { draft.showQuick = e.target.checked; live(); } }), "Show quick buttons under the reactor"),
    qa,
    h("details", {}, h("summary", { class: "tiny" }, "Copy or paste a whole look"),
      json, h("div", { class: "row", style: "gap:8px;margin-top:6px" },
        h("button", { class: "btn small", type: "button", onclick: () => { json.value = JSON.stringify(normalize(draft), null, 1); json.select(); navigator.clipboard?.writeText(json.value).then(() => toast("Copied"), () => {}); } }, "Copy current look"),
        h("button", { class: "btn small", type: "button", onclick: () => {
          try { Object.assign(draft, normalize(JSON.parse(json.value))); live(); toast("Look loaded", "Save to keep it."); openHudEditor(draft); } catch { toast("That isn't a HUD look", "Paste text copied from this box.", "high"); } } }, "Use pasted look"))),
    h("div", { class: "foot" },
      h("button", { class: "btn primary", type: "button", onclick: async () => { if (await save(draft, where)) { toast("HUD saved", where === "device" ? "This device only." : where === "person" ? `${person}'s HUD.` : "For everyone."); close(); } } }, "Save"),
      h("button", { class: "btn", type: "button", onclick: () => { apply(saved); close(); } }, "Cancel"),
      h("button", { class: "btn danger", type: "button", onclick: async () => { if (!confirm(where === "device" ? "Stop using this device's own look?" : where === "person" ? `Reset ${person}'s HUD to the default?` : "Reset the default HUD to Edwin's original look?")) return; await reset(where); close(); toast("HUD reset"); } }, "Reset")));
  document.body.append(box);
}
