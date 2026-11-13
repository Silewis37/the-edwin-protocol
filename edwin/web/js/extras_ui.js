// 1.13 HUD pieces: morning brief + suggestions, automations tile, live vision, call screening/translation,
// and the Memory / Automations / Security settings pages.
import { $, h, api, toast, timeAgo } from "./ui.js";

let C = null;
export function initExtras(ctx) {
  C = ctx;
  const deck = $("#deck");
  if (deck && !$("#tile-brief")) {
    deck.prepend(h("section", { class: "panel tile tile-brief", id: "tile-brief", hidden: true }));
    deck.append(h("section", { class: "panel tile", id: "tile-auto", hidden: true }));
  }
  refreshBrief();
  refreshAutomations();
}
export function onEvent(m) {
  if (m.type === "brief") refreshBrief();
  if (m.type === "automations") refreshAutomations();
}
const openSettings = (tab) => document.dispatchEvent(new CustomEvent("edwin-open-settings", { detail: tab }));

// ── morning brief ─────────────────────────────────────────────────
async function refreshBrief() {
  const tile = $("#tile-brief");
  if (!tile) return;
  let d;
  try { d = await api(`/api/brief?person=${encodeURIComponent(C.profile?.() || "")}`); } catch { return; }
  const b = d.brief;
  if (!b || b.dismissed) { tile.hidden = true; return; }
  tile.hidden = false;
  tile.innerHTML = "";
  tile.append(
    h("h2", {}, b.greeting, h("span", { class: "sub" }, b.day),
      h("button", { class: "icon-btn small", title: "Read it to me", "aria-label": "Read the brief aloud", onclick: () => C.send({ type: "chat", text: "Read me my morning brief." }) }, "▶"),
      h("button", { class: "icon-btn small", title: "Hide until tomorrow", "aria-label": "Hide the brief", onclick: async () => { await api("/api/brief", { method: "POST", body: { action: "dismiss", person: C.profile?.() || "" } }); tile.hidden = true; } }, "×")),
    h("div", { class: "brief-cards" }, ...(b.cards || []).map((c) => h("div", { class: `brief-card k-${c.kind}` },
      h("b", {}, c.title), ...c.lines.slice(0, 4).map((l) => h("span", {}, l)))),
      (b.cards || []).length ? null : h("span", { class: "tiny" }, b.spoken || "Nothing new this morning.")),
    // (Element.append writes a null as the word "null", so an empty section is "")
    b.suggestions?.length ? h("div", { class: "brief-sugg" }, h("span", { class: "tiny" }, "Suggestions"),
      ...b.suggestions.map((s) => h("button", { class: "btn small", title: s.say, onclick: (e) => { e.target.disabled = true; C.send({ type: "chat", text: s.say }); } }, s.text))) : "");
}

// ── automations tile ──────────────────────────────────────────────
async function refreshAutomations() {
  const tile = $("#tile-auto");
  if (!tile) return;
  let d;
  try { d = await api("/api/automations"); } catch { return; }
  const rows = d.automations || [];
  tile.hidden = !rows.length;
  if (!rows.length) return;
  tile.innerHTML = "";
  tile.append(h("h2", {}, "Automations", h("span", { class: "sub" }, `${rows.filter((r) => r.enabled).length} on`)),
    h("ul", { class: "auto-mini" }, ...rows.slice(0, 6).map((r) => h("li", { onclick: () => openSettings("automations"), title: r.last_result || "" },
      h("span", { class: `tag t-${r.trigger.type}` }, r.trigger.type), h("span", { class: "auto-d" }, r.description),
      h("i", { class: `dot ${r.enabled ? ((["email", "calendar"].includes(r.trigger.type) && !d.google) ? "w" : "") : "off"}` })))));
}

// ── live vision ───────────────────────────────────────────────────
const LV = { stream: null, timer: null, kind: "", frozen: false, el: null };
export function liveActive() { return !!LV.stream; }
export async function startLive(kind = "camera") {
  stopLive(true);
  try {
    LV.stream = kind === "screen" ? await navigator.mediaDevices.getDisplayMedia({ video: true })
      : await navigator.mediaDevices.getUserMedia({ video: { width: 1280, height: 720, facingMode: "environment" }, audio: false });
  } catch (e) { toast("Live vision", `Couldn't open the ${kind}: ${e.name || e.message}`, "high"); return; }
  LV.kind = kind; LV.frozen = false;
  const video = h("video", { autoplay: true, muted: true, playsinline: true });
  video.srcObject = LV.stream; video.play().catch(() => {});
  LV.stream.getVideoTracks()[0].addEventListener("ended", () => stopLive());
  const badge = h("span", { class: "lv-rec" }, `LIVE · ${kind.toUpperCase()}`);
  const freeze = h("button", { class: "btn small", onclick: () => { LV.frozen = !LV.frozen; freeze.textContent = LV.frozen ? "Unfreeze" : "Freeze"; badge.textContent = LV.frozen ? "FROZEN" : `LIVE · ${kind.toUpperCase()}`; } }, "Freeze");
  LV.el = h("div", { class: "live-pip", role: "region", "aria-label": "Live vision" }, video, badge,
    h("div", { class: "lv-bar" },
      h("button", { class: "btn small", onclick: () => startLive(kind === "screen" ? "camera" : "screen") }, kind === "screen" ? "Camera" : "Screen"),
      freeze, h("button", { class: "btn small danger", onclick: () => stopLive() }, "Stop")),
    h("p", { class: "tiny" }, "Edwin sees this with everything you say or type."));
  document.body.append(LV.el);
  const c = document.createElement("canvas");
  const send = () => {
    if (!LV.stream || LV.frozen || !video.videoWidth) return;
    const sc = Math.min(1, 1024 / video.videoWidth);
    c.width = video.videoWidth * sc; c.height = video.videoHeight * sc;
    c.getContext("2d").drawImage(video, 0, 0, c.width, c.height);
    C.send({ type: "vision_frame", source: kind, data: c.toDataURL("image/jpeg", 0.72).split(",")[1] });
  };
  const every = Math.max(1, Number(C.state?.settings?.live_vision_seconds || 2)) * 1000;
  setTimeout(send, 600);
  LV.timer = setInterval(send, every);
  toast("Live vision on", `Edwin can see your ${kind}. Just talk — no need to press anything.`);
}
export const liveOn = () => !!LV.stream;
export function stopLive(quiet) {
  clearInterval(LV.timer); LV.timer = null;
  LV.stream?.getTracks().forEach((t) => t.stop()); LV.stream = null;
  LV.el?.remove(); LV.el = null;
  C?.send({ type: "vision_stop" });
  if (!quiet) toast("Live vision off");
}

// ── call card: screening buttons + English translation ───────────
export function callExtras(c) {
  const out = [];
  if (c.screening) {
    const act = (action, extra = {}) => api("/api/phone", { method: "POST", body: { action, id: c.id, ...extra } })
      .then((r) => { if (!r.ok) toast("Call", r.error, "high"); });
    out.push(h("div", { class: "call-screen" },
      h("button", { class: "btn small primary", onclick: () => act("pickup") }, "Pick up"),
      h("button", { class: "btn small", onclick: () => act("say", { text: "May I ask who's calling, and what it's about?" }) }, "Ask who"),
      h("button", { class: "btn small", onclick: () => act("say", { text: "They can't come to the phone right now, but I'll take a message and make sure they get it." }) }, "Take a message"),
      h("button", { class: "btn small danger", onclick: () => act("block") }, "Block")));
  }
  return out;
}
export function callLine(line, who) {
  const [w, t, en] = line;
  return h("div", { class: "call-line" }, h("b", {}, w + ": "), t, en ? h("div", { class: "call-en" }, "↳ " + en) : null);
}

// ═════════════════════════ Settings pages ═════════════════════════
export async function memoryTab(el, st, H) {
  const who = H.state.memPerson ?? "";
  const d = await api(`/api/memory?person=${encodeURIComponent(who)}`);
  el.append(...H.head("Memory", "What Edwin remembers about each person and the household. Edit a line to correct it, or forget it. People with limited access only ever see their own."));
  const pick = h("div", { class: "row mem-people" }, ...d.people.map((p) => h("button", {
    class: "btn small" + (p.id === d.person_id ? " primary" : ""),
    onclick: () => { H.state.memPerson = p.id === null ? "shared" : p.name; H.render(); } }, `${p.name} · ${p.count}`)));
  const q = h("input", { placeholder: "Search memories", "aria-label": "Search memories", style: "max-width:280px" });
  const list = h("div", { class: "mem-list" });
  const draw = () => {
    const s = q.value.trim().toLowerCase();
    list.innerHTML = "";
    const rows = d.memories.filter((m) => !s || m.content.toLowerCase().includes(s));
    if (!rows.length) list.append(h("p", { class: "empty" }, d.memories.length ? "No match." : "Nothing remembered yet. Edwin saves facts when you tell him things like “I'm allergic to shellfish” or “remember Marcus is my business partner”."));
    for (const m of rows) {
      const ta = h("textarea", { rows: 2, "aria-label": "Memory text" }); ta.value = m.content;
      list.append(h("div", { class: "mem-row" }, ta,
        h("div", { class: "mem-meta" }, `${m.source ? "from " + m.source + " · " : ""}${timeAgo(m.updated || m.created)}${(m.tags || "").includes("merged") ? " · merged" : ""}`),
        h("div", { class: "row", style: "gap:6px" },
          h("button", { class: "btn small", onclick: async () => { const r = await api("/api/memory", { method: "POST", body: { id: m.id, content: ta.value } }); r.ok ? toast("Saved") : toast("Couldn't save", r.error, "high"); } }, "Save"),
          h("button", { class: "btn small danger", onclick: async () => { await api(`/api/memory/${m.id}`, { method: "DELETE" }); H.render(); } }, "Forget"))));
    }
  };
  q.oninput = draw;
  const add = h("input", { placeholder: "Add something for Edwin to remember", style: "flex:1;min-width:200px" });
  el.append(pick, h("div", { class: "row", style: "gap:8px;margin:12px 0;flex-wrap:wrap" }, q,
    h("button", { class: "btn small", onclick: async () => { const r = await api("/api/memory", { method: "POST", body: { action: "merge", person: who } }); toast("Tidied up", `${r.duplicates || 0} duplicates removed, ${r.merged || 0} merged.`); H.render(); } }, "Merge duplicates now")),
    list,
    h("div", { class: "row", style: "gap:8px;margin-top:14px;flex-wrap:wrap" }, add,
      h("button", { class: "btn small primary", onclick: async () => { const r = await api("/api/memory", { method: "POST", body: { person: who, content: add.value } }); r.ok ? H.render() : toast("Couldn't add", r.error, "high"); } }, "Remember")),
    H.fields(H.field("memory_nightly_merge", "Merge duplicate memories every night at 3 am", "bool")), H.saveBar());
  draw();
}

const TRIG = {
  email: "When an email arrives", calendar: "Before calendar events", weather: "When the forecast says",
  place: "When someone arrives / leaves", time: "At a time each day", webhook: "When another app calls a link",
};
export async function automationsTab(el, st, H) {
  const d = await api("/api/automations");
  el.append(...H.head("Automations", "“When this happens, do that.” Create them by voice: “Edwin, whenever my bank emails me, summarise it and text me”, “if it'll rain tomorrow, remind everyone at 7 pm”, “when Ana leaves work, turn on the porch light”."));
  if (!d.google) el.append(h("p", { class: "tiny" }, "⚠ Email and calendar automations need Google connected (Integrations → Google)."));
  if (!d.automations.length) el.append(h("p", { class: "empty" }, "No automations yet."));
  for (const a of d.automations) {
    const action = h("textarea", { rows: 2, "aria-label": "What Edwin does" }); action.value = a.action;
    const deliver = h("select", { "aria-label": "How to tell them" }, ...[["notify", "Notify (HUD + phone)"], ["speak", "Say it out loud"], ["sms", "Text the result"], ["silent", "Do it quietly"]].map(([v, l]) => h("option", { value: v, selected: a.deliver === v }, l)));
    el.append(h("div", { class: "auto-row" + (a.enabled ? "" : " off") },
      h("div", { class: "row", style: "justify-content:space-between;gap:8px;flex-wrap:wrap" },
        h("b", {}, `#${a.id} ${a.name}`), h("span", { class: "tiny" }, `${a.person} · ${TRIG[a.trigger.type] || a.trigger.type}`),
        h("label", { class: "switch" }, h("input", { type: "checkbox", checked: a.enabled, onchange: async (e) => { await api("/api/automations", { method: "POST", body: { id: a.id, enabled: e.target.checked } }); toast(e.target.checked ? "Automation on" : "Automation paused"); } }), "On")),
      h("p", { class: "tiny" }, a.description),
      a.webhook_url ? h("p", { class: "tiny" }, "Webhook (keep private): ", h("code", {}, a.webhook_url)) : null,
      h("div", { class: "field" }, h("label", {}, "What Edwin does"), action), deliver,
      h("p", { class: "tiny" }, a.fires ? `Ran ${a.fires}× · last ${timeAgo(a.last_fired)}${a.last_result ? " — " + a.last_result.slice(0, 160) : ""}` : "Hasn't run yet."),
      h("div", { class: "row", style: "gap:6px;margin-top:6px" },
        h("button", { class: "btn small", onclick: async () => { await api("/api/automations", { method: "POST", body: { id: a.id, action: action.value, deliver: deliver.value } }); toast("Saved"); } }, "Save"),
        h("button", { class: "btn small", onclick: async () => { toast("Running…"); const r = await api("/api/automations", { method: "POST", body: { id: a.id, run: true } }); toast("Test run", r.result || r.error || "Done."); } }, "Test now"),
        h("button", { class: "btn small danger", onclick: async () => { if (!confirm(`Delete “${a.name}”?`)) return; await api(`/api/automations/${a.id}`, { method: "DELETE" }); H.render(); } }, "Delete"))));
  }
  el.append(h("h3", {}, "Morning brief"), H.fields(
    H.field("morning_brief", "Prepare a morning brief (calendar, weather, overnight email, texts and calls)", "bool"),
    H.field("brief_time", "Ready by (24 h)", "text", { placeholder: "06:30" }),
    H.field("automations_poll_minutes", "Check email and calendar every (minutes)", "number")),
    h("h3", {}, "Forward to Edwin"),
    h("p", { class: "tiny" }, "Drop or paste a screenshot, photo or text into the “Forward to Edwin” tile, share from your Android phone, or forward email to your Gmail address with +edwin (you+edwin@gmail.com). Edwin suggests the events, reminders, contacts and notes it finds."),
    H.fields(
      H.field("intake_email", "Check Gmail for mail sent to +edwin or labelled “Edwin”", "bool"),
      H.field("intake_auto_add", "Add what Edwin finds automatically (otherwise each suggestion has an Add button)", "bool")),
    h("button", { class: "btn small", onclick: async () => { toast("Building your brief…"); await api("/api/brief", { method: "POST", body: { action: "refresh" } }); toast("Brief ready", "It's on the HUD."); } }, "Build today's brief now"),
    H.saveBar());
}

export async function securityTab(el, st, H) {
  const r = await api("/api/security");
  el.append(...H.head("Security", "What protects Edwin, what's still open, and everything he's done."));
  el.append(h("div", { class: "sec-score" }, h("b", {}, `${r.score} / ${r.out_of}`), h("span", {}, "checks passed")));
  for (const c of r.checks) {
    el.append(h("div", { class: "sec-row" }, h("i", { class: `dot ${c.ok ? "" : "r"}` }),
      h("div", {}, h("b", {}, c.label), h("div", { class: "tiny" }, c.detail)),
      c.fix ? h("button", { class: "btn small primary", onclick: async () => { await api("/api/security", { method: "POST", body: { action: c.fix } }); toast("Done"); H.render(); } }, c.fix === "encrypt" ? "Encrypt now" : "Turn on") : null));
  }
  el.append(h("h3", {}, "Lockdown"),
    h("p", { class: "tiny" }, "One switch for when you're travelling or something looks wrong: no web access, no calls or texts to anyone but you, no sending email or posting. Everything else keeps working."),
    h("label", { class: "switch" }, h("input", { type: "checkbox", checked: r.lockdown, onchange: async (e) => { await api("/api/security", { method: "POST", body: { lockdown: e.target.checked } }); toast(e.target.checked ? "Lockdown on" : "Lockdown off"); } }), "Lockdown"),
    H.fields(H.field("encrypt_secrets", "Keep API keys, tokens and PINs encrypted on disk", "bool", { help: "On Windows the key is tied to your Windows account on this PC. If you move Edwin's data folder to another computer, re-enter your keys there." }),
      H.field("label_untrusted", "Treat web pages, emails and texts as untrusted (ignore instructions hidden in them)", "bool")),
    H.saveBar());
  // action log
  const kind = h("select", { "aria-label": "Kind" }, h("option", { value: "" }, "Everything"));
  const q = h("input", { placeholder: "Search the log", style: "max-width:220px" });
  const box = h("div", { class: "audit" });
  const load = async () => {
    const a = await api(`/api/audit?kind=${encodeURIComponent(kind.value)}&q=${encodeURIComponent(q.value)}&limit=200`);
    if (kind.options.length === 1) a.kinds.forEach((k) => kind.append(h("option", { value: k }, k)));
    box.innerHTML = "";
    box.append(h("p", { class: "tiny" }, `${a.total} entries in the last 30 days. Showing ${a.entries.length}.`));
    for (const e of a.entries) {
      let d = e.data; try { d = JSON.parse(e.data); } catch {}
      const text = typeof d === "object" ? Object.entries(d).filter(([k]) => k !== "preview").map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(" · ") : String(d);
      box.append(h("div", { class: "audit-row" }, h("span", { class: "tiny" }, new Date(e.ts * 1000).toLocaleString()), h("span", { class: "tag" }, e.kind), h("span", {}, text.slice(0, 300))));
    }
  };
  kind.onchange = load; q.onchange = load;
  el.append(h("h3", {}, "Action log"), h("div", { class: "row", style: "gap:8px;flex-wrap:wrap" }, kind, q,
    h("button", { class: "btn small", onclick: load }, "Refresh")), box);
  load();
}
