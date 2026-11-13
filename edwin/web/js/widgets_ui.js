// HUD widgets (a tile per integration, chosen in the customizer) and modes / agents (chips under the reactor,
// each with its own reactor colour, editable right here).
import { $, $$, h, api, toast, timeAgo } from "./ui.js";
import { Reactor, DESIGNS } from "./reactor.js";

let C = null;
const timers = new Map();
let CATALOG = null;
export async function catalog() {
  if (!CATALOG) { try { CATALOG = (await api("/api/widgets")).catalog; } catch { CATALOG = []; } }
  return CATALOG;
}
export function initWidgets(ctx) { C = ctx; }
const openSettings = (tab) => document.dispatchEvent(new CustomEvent("edwin-open-settings", { detail: tab }));

// Make the deck match the list of widgets in the look: add missing tiles, remove old ones.
export function syncWidgets(list) {
  const deck = $("#deck");
  if (!deck) return;
  const want = new Map((list || []).map((w) => [w.id, w]));
  for (const el of $$(".tile-widget", deck)) if (!want.has(el.id)) { clearInterval(timers.get(el.id)); timers.delete(el.id); el.remove(); }
  for (const w of want.values()) {
    let el = document.getElementById(w.id);
    const sig = JSON.stringify([w.type, w.args]);
    if (el && el.dataset.sig === sig) continue;
    if (!el) { el = h("section", { class: "panel tile tile-widget", id: w.id }); deck.append(el); }
    el.dataset.sig = sig; el.dataset.type = w.type;
    loadWidget(el, w);
    clearInterval(timers.get(w.id));
    timers.set(w.id, setInterval(() => document.hidden || loadWidget(el, w), 60000));
  }
}

async function loadWidget(el, w, fresh = false) {
  let d;
  try { d = await api("/api/widgets/data", { method: "POST", body: { type: w.type, args: w.args || {}, fresh } }); }
  catch (e) { d = { title: w.type, lines: [], error: e.message }; }
  const label = (CATALOG || []).find((c) => c.type === w.type)?.label || w.type;
  el.className = `panel tile tile-widget w-${w.type}${d.state ? " st-" + d.state : ""}`;
  el.innerHTML = "";
  el.append(h("h2", {}, d.title || label,
    d.updated ? h("span", { class: "sub" }, timeAgo(d.updated)) : null,
    h("button", { class: "icon-btn small", title: "Refresh", "aria-label": `Refresh ${label}`, onclick: () => loadWidget(el, w, true) }, "↻")));
  if (d.big) el.append(h("div", { class: "w-big" }, d.big));
  if (d.error) {
    el.append(h("p", { class: "tiny" }, d.error));
    if (d.setup) el.append(h("button", { class: "btn small", onclick: () => openSettings("integrations") }, "Set it up"));
  }
  if (d.lines?.length) el.append(h("ul", { class: "w-lines" }, ...d.lines.map((l) => h("li", { class: l.st ? `st-${l.st}` : "" },
    h("span", { class: "w-t" }, l.t), l.v ? h("b", { class: "w-v" }, l.v) : null, l.s ? h("span", { class: "w-s" }, l.s) : null))));
  if (w.type === "security") {
    el.append(h("div", { class: "row", style: "gap:6px;margin-top:8px" },
      h("button", { class: `btn small ${d.lockdown ? "primary" : "danger"}`, onclick: async () => {
        if (d.lockdown && !confirm("Turn the security lockdown off?")) return;
        await api("/api/security", { method: "POST", body: { lockdown: !d.lockdown } });
        toast(d.lockdown ? "Lockdown off" : "Lockdown on"); loadWidget(el, w, true); } }, d.lockdown ? "End lockdown" : "Lockdown"),
      h("button", { class: "btn small", onclick: () => openSettings("security") }, "Security center")));
  }
}

// ── modes ─────────────────────────────────────────────────────────
let MODES = { modes: [], active: "" };
let onMode = () => {};
export function setModeListener(fn) { onMode = fn; }
export const activeMode = () => MODES.modes.find((m) => m.name === MODES.active) || null;

export async function loadModes() {
  try { MODES = await api(`/api/modes?person=${encodeURIComponent(C?.profile?.() || "")}`); } catch { return; }
  drawChips();
  onMode(activeMode());
  drawAgents();
}

// ── the 3 most recent agents: the active one is the main reactor, the other two stand behind it, one each side ──
const rgbOf = (hex) => { const m = /^#?([0-9a-f]{6})$/i.exec(hex || ""); if (!m) return null; const n = parseInt(m[1], 16); return [n >> 16, (n >> 8) & 255, n & 255]; };
let BASE = { ice: null, arc: null, style: "rings" };
export function setBaseTheme(t) { BASE = t; drawAgents(); if (MODES.modes.length) drawChips(); }
const sides = {};
let sideState = "idle";
// standby / offline: the agents beside the main reactor power down with it
export function setAgentsState(st) {
  sideState = st === "offline" ? "offline" : "idle";
  for (const s of Object.values(sides)) s.reactor.setState(sideState);
}
function drawAgents() {
  const wrap = $(".reactor-wrap");
  if (!wrap || !MODES.recent) return;
  let main = $("#agent-name");
  if (!main) { main = h("div", { id: "agent-name", class: "agent-name", "aria-live": "polite" }); wrap.append(main); }
  const [cur, ...others] = MODES.recent;
  main.textContent = cur?.label || "";
  main.title = cur?.name ? `${cur.name} mode` : "Normal";
  ["left", "right"].forEach((side, i) => {
    const a = others[i];
    let s = sides[side];
    if (!s) {
      const cv = h("canvas", { "aria-hidden": "true" });
      const lab = h("span", { class: "agent-side-name" });
      const el = h("button", { type: "button", class: `agent-side ${side}`, onclick: () => s.agent != null && switchMode(s.agent) }, cv, lab);
      wrap.prepend(el);
      s = sides[side] = { el, lab, reactor: new Reactor(cv, {}) };
      s.reactor.setState(sideState);
    }
    s.el.hidden = !a;
    if (!a) return;
    s.agent = a.name;
    s.lab.textContent = a.label;
    s.el.title = `Switch to ${a.label}${a.name ? ` (${a.name} mode)` : ""}`;
    s.el.setAttribute("aria-label", s.el.title);
    s.reactor.theme = { ice: rgbOf(a.color) || BASE.ice, arc: rgbOf(a.core) || BASE.arc, style: a.reactor || BASE.style, glow: 0.7 };
  });
}
function drawChips() {
  let bar = $("#mode-bar");
  if (!bar) { bar = h("div", { id: "mode-bar", class: "mode-bar", role: "group", "aria-label": "Mode" }); $("#caption")?.after(bar); }
  bar.innerHTML = "";
  const base = BASE.ice ? "#" + BASE.ice.map((x) => x.toString(16).padStart(2, "0")).join("") : "";
  const chip = (name, color) => h("button", {
    type: "button", class: "mode-chip" + ((MODES.active || "") === name ? " on" : ""), style: (color || base) ? `--mc:${color || base}` : "",
    "aria-pressed": String((MODES.active || "") === name), title: name ? `${name} mode` : "Normal",
    onclick: () => switchMode(name) }, h("i", {}), name || "Normal");
  bar.append(chip("", ""), ...MODES.modes.map((m) => chip(m.name, m.color || "")),
    h("button", { type: "button", class: "mode-chip edit", title: "Create and edit modes", "aria-label": "Edit modes", onclick: () => openModeEditor() }, "✎"));
  document.dispatchEvent(new CustomEvent("edwin-mode"));
}
export async function switchMode(name) {
  const r = await api("/api/modes", { method: "POST", body: { active: name, person: C?.profile?.() || "" } });
  if (!r.ok) return toast("Couldn't switch mode", r.error, "high");
  MODES.active = r.active; drawChips(); onMode(activeMode());
  toast(r.active ? `${r.active} mode` : "Normal mode", r.active ? "Edwin's instructions, tools and reactor follow this mode." : "");
}

// ── each agent's own voice (one per voice engine; blank = the normal voice from Settings → Voice) ──
const VOICE_HELP = {
  elevenlabs: ["ElevenLabs voice ID", "e.g. JBFqnCBsd6RMkjVDRZzb — copy it from elevenlabs.io → Voices (⋯ → Copy voice ID)"],
  edge: ["Microsoft voice", "e.g. en-US-GuyNeural, en-GB-SoniaNeural, en-AU-WilliamNeural"],
  openai: ["OpenAI voice", "onyx, ash, echo, fable, sage, alloy, coral, nova, shimmer or ballad"],
};
async function previewVoice(m, voice) {
  C?.player?.unlock?.();
  const text = `Hello, I'm ${m.agent || m.name || "your agent"}. This is how I'll sound.`;
  const r = await fetch("/api/tts/preview", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text, voice }) });
  if (!r.ok) return toast("Preview failed", `HTTP ${r.status}`, "high");
  if ((r.headers.get("content-type") || "").includes("json")) return toast("No preview", "This voice engine speaks in the browser, so agents can't have their own voice with it. Pick ElevenLabs, Microsoft or OpenAI in Settings → Voice.");
  const b = new Uint8Array(await r.arrayBuffer());
  let s = ""; for (let i = 0; i < b.length; i += 0x8000) s += String.fromCharCode.apply(null, b.subarray(i, i + 0x8000));
  C.player.enqueueAudio(btoa(s)); C.player.endTurn();
}
function voiceRow(m, engine) {
  const help = VOICE_HELP[engine];
  if (!help) return h("p", { class: "tiny" }, "Voice: agents get their own voices with ElevenLabs, Microsoft or OpenAI voices (Settings → Voice → Voice engine).");
  m.voices = m.voices || {};
  const inp = h("input", { type: "text", value: m.voices[engine] || "", size: 26, placeholder: "blank = Edwin's normal voice", title: help[1],
    oninput: (e) => { const v = e.target.value.trim(); if (v) m.voices[engine] = v; else delete m.voices[engine]; } });
  return h("div", { class: "row", style: "gap:8px;align-items:end;flex-wrap:wrap" },
    h("label", { title: help[1] }, `Voice · ${help[0]}`, inp),
    h("button", { class: "btn small", type: "button", onclick: () => previewVoice(m, inp.value.trim()) }, "▶ Preview"),
    h("span", { class: "tiny" }, help[1]));
}

export async function openModeEditor() {
  $(".mode-ed")?.remove();
  const d = await api(`/api/modes?person=${encodeURIComponent(C?.profile?.() || "")}`);
  const list = JSON.parse(JSON.stringify(d.modes));
  const box = h("div", { class: "mode-ed-list" });
  const draw = () => {
    box.innerHTML = "";
    list.forEach((m, i) => {
      const areas = h("div", { class: "mode-areas" }, ...d.areas.map((a) => h("label", { class: "chk" },
        h("input", { type: "checkbox", checked: (m.areas || []).includes(a.id), onchange: (e) => {
          m.areas = e.target.checked ? [...(m.areas || []), a.id] : (m.areas || []).filter((x) => x !== a.id); } }), a.label)));
      const ins = h("textarea", { rows: 3, "aria-label": "Instructions", oninput: (e) => { m.instructions = e.target.value; } }); ins.value = m.instructions || "";
      box.append(h("div", { class: "mode-card", style: `--mc:${m.color || "var(--ice)"}` },
        h("div", { class: "row", style: "gap:8px;flex-wrap:wrap;align-items:end" },
          h("label", {}, "Mode", h("input", { type: "text", value: m.name, size: 10, oninput: (e) => { m.name = e.target.value; } })),
          h("label", { title: "What you call this agent, e.g. Forge. Shown under its reactor; say it to switch to it." }, "Agent name",
            h("input", { type: "text", value: m.agent || "", size: 10, placeholder: "e.g. Forge", oninput: (e) => { m.agent = e.target.value; } })),
          h("label", {}, "Reactor", h("input", { type: "color", value: m.color || "#8FE3FF", oninput: (e) => { m.color = e.target.value; e.target.closest(".mode-card").style.setProperty("--mc", m.color); } })),
          h("label", {}, "Core", h("input", { type: "color", value: m.core || "#E8FBFF", oninput: (e) => { m.core = e.target.value; } })),
          h("label", {}, "Reactor design", h("select", { onchange: (e) => { m.reactor = e.target.value; } },
            ...[["", "Same as Edwin's"], ...DESIGNS].map(([v, l]) => h("option", { value: v, selected: (m.reactor || "") === v }, l)))),
          h("label", {}, "AI", h("select", { onchange: (e) => { m.model = e.target.value; } },
            ...[["auto", "Automatic"], ["deep", "Deep thinking (Claude)"], ["fast", "Fast"], ["local", "Local AI"]].map(([v, l]) => h("option", { value: v, selected: (m.model || "auto") === v }, l)))),
          h("a", { class: "btn small", target: "_blank", rel: "noopener", href: `/agent/${(m.agent || m.name || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")}`,
            title: "This agent's own page — chat with just this agent, and install it as its own app (browser menu → Install / Add to Home Screen). Save first if you renamed it." }, "Own page ↗"),
          h("button", { class: "btn small danger", type: "button", onclick: () => { list.splice(i, 1); draw(); } }, "Delete")),
        voiceRow(m, d.tts_provider),
        h("label", {}, "Instructions (how Edwin behaves in this mode)", ins),
        h("details", {}, h("summary", { class: "tiny" }, (m.areas || []).length ? `Only these tools: ${m.areas.length} areas` : "Tools: everything (pick areas to focus this mode)"), areas)));
    });
  };
  draw();
  const ov = h("div", { class: "mode-ed", role: "dialog", "aria-label": "Modes" },
    h("div", { class: "mode-ed-in" },
      h("h2", {}, "Modes & agents", h("button", { class: "icon-btn small", style: "margin-left:auto", "aria-label": "Close", onclick: () => ov.remove() }, "×")),
      h("p", { class: "tiny" }, "Each mode is an agent with its own name, voice, instructions, reactor colour, AI and tools. Your three most recent agents stand around the main reactor; tap one to switch."),
      h("label", { class: "chk", style: "display:flex;gap:8px;align-items:center" },
        h("input", { type: "checkbox", checked: d.callout, onchange: async (e) => { await api("/api/modes", { method: "POST", body: { callout: e.target.checked } }); toast(e.target.checked ? "Call agents by name: on" : "Call agents by name: off"); } }),
        "Call an agent by name to make it the active one (“Forge, run the tests”, “hey Ledger…”). Their names also wake Edwin."),
      h("label", { class: "row", style: "gap:8px;align-items:center;flex-wrap:wrap" }, "When you call an agent by name, open",
        h("select", { onchange: async (e) => { const r = await api("/api/modes", { method: "POST", body: { new_chat: e.target.value } }); if (r.ok) toast("Saved"); } },
          ...[["new", "a new chat each time"], ["reuse", "that agent's own chat (one per agent)"], ["off", "nothing — stay in this chat"]]
            .map(([v, l]) => h("option", { value: v, selected: (d.new_chat || "new") === v }, l))),
        h("span", { class: "tiny" }, "“Edwin, …” takes you back to the chat you were in.")),
      box,
      h("div", { class: "row", style: "gap:8px;margin-top:10px;flex-wrap:wrap" },
        h("button", { class: "btn small", type: "button", onclick: () => { list.push({ name: "New mode", color: "#8FE3FF", model: "auto", areas: [], instructions: "" }); draw(); } }, "+ New mode"),
        h("button", { class: "btn primary", type: "button", onclick: async () => {
          const r = await api("/api/modes", { method: "POST", body: { modes: list } });
          if (!r.ok) return toast("Couldn't save", r.error, "high");
          toast("Modes saved"); ov.remove(); loadModes(); } }, "Save"),
        h("button", { class: "btn", type: "button", onclick: () => ov.remove() }, "Cancel"))));
  document.body.append(ov);
}
