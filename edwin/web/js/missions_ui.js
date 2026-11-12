// 1.21: the Missions board (long background jobs you can watch, pause, steer, answer and take over) and the
// "Forward to Edwin" tile (drop or paste a picture or text → suggested events, reminders, contacts, notes).
import { $, h, api, toast, timeAgo } from "./ui.js";

let C = null;
const UI = { newOpen: false, open: new Set(), agents: [] };

export function initMissions(ctx) {
  C = ctx;
  const deck = $("#deck");
  if (deck && !$("#tile-missions")) {
    deck.append(h("section", { class: "panel tile tile-missions", id: "tile-missions", "aria-label": "Missions" }));
    deck.append(h("section", { class: "panel tile tile-intake", id: "tile-intake", "aria-label": "Forward to Edwin" }));
  }
  refreshMissions();
  refreshIntake();
  if (new URLSearchParams(location.search).get("intake")) {
    toast("Forwarded to Edwin", "Reading it now — suggestions appear in the Forward to Edwin tile.");
    history.replaceState(null, "", "/");
  }
}
export function onEvent(m) {
  if (m.type === "missions") refreshMissions();
  if (m.type === "intake") refreshIntake();
}
const who = () => C?.profile?.() || "";

// ═══════════════════════════ Missions board ═══════════════════════════
const STATUS = {
  queued: ["Queued", "q"], running: ["Working", "run"], paused: ["Paused", "pause"], waiting: ["Needs you", "wait"],
  done: ["Done", "done"], stopped: ["Stopped", "stop"], failed: ["Failed", "fail"],
};

async function refreshMissions() {
  const tile = $("#tile-missions");
  if (!tile) return;
  let d;
  try { d = await api("/api/missions"); } catch { return; }
  UI.agents = d.agents || [];
  const rows = d.missions || [];
  const live = rows.filter((m) => ["queued", "running", "paused", "waiting"].includes(m.status));
  const old = rows.filter((m) => !live.includes(m)).slice(0, 3);
  const focusId = document.activeElement?.dataset?.mission;          // keep typing in an answer box across refreshes
  const kept = focusId ? document.activeElement.value : "";
  tile.innerHTML = "";
  tile.append(h("h2", {}, "Missions",
    h("span", { class: "sub" }, live.length ? `${live.length} active` : "background jobs"),
    h("button", { class: "icon-btn small", title: "New mission", "aria-label": "New mission",
      onclick: () => { UI.newOpen = !UI.newOpen; refreshMissions(); } }, UI.newOpen ? "×" : "+")));
  if (UI.newOpen) tile.append(newForm());
  if (!rows.length && !UI.newOpen) {
    tile.append(h("p", { class: "tiny mis-empty" }, "Give Edwin a longer job to work on by himself — research, compare, go through emails, plan, draft. ",
      h("button", { class: "btn small", onclick: () => { UI.newOpen = true; refreshMissions(); } }, "Start a mission")));
  }
  const list = h("div", { class: "mis-list" }, ...live.map(card), ...old.map(card));
  tile.append(list);
  if (focusId) {
    const box = tile.querySelector(`[data-mission="${focusId}"]`);
    if (box) { box.value = kept; box.focus(); }
  }
}

function newForm() {
  const goal = h("textarea", { class: "field", rows: 3, placeholder: "e.g. Research heat pumps for a 2,000 sq ft house in North Carolina and give me a shortlist of 3 with prices", "aria-label": "Mission goal" });
  const agent = h("select", { class: "field", "aria-label": "Who works on it" }, ...UI.agents.map((a, i) => h("option", { value: i ? a : "" }, a)));
  const steps = h("select", { class: "field", "aria-label": "Step limit" },
    ...[[6, "Short (6 steps)"], [12, "Normal (12 steps)"], [25, "Long (25 steps)"]].map(([v, l]) => h("option", { value: v, selected: v === 12 }, l)));
  const msg = h("p", { class: "tiny" });
  const go = h("button", { class: "btn primary small", onclick: async () => {
    go.disabled = true;
    const r = await api("/api/missions", { method: "POST", body: { goal: goal.value, agent: agent.value, max_steps: +steps.value, person: who() } }).catch((e) => ({ error: e.message }));
    go.disabled = false;
    if (!r.ok) { msg.textContent = r.error || "Couldn't start it."; return; }
    UI.newOpen = false;
    refreshMissions();
  } }, "Start mission");
  return h("div", { class: "mis-new" }, goal, h("div", { class: "row", style: "gap:8px;flex-wrap:wrap" }, agent, steps, go), msg);
}

function card(m) {
  const [label, cls] = STATUS[m.status] || [m.status, ""];
  const act = (action, body = {}) => api(`/api/missions/${m.id}`, { method: "POST", body: { action, person: who(), ...body } })
    .then((r) => { if (!r.ok) toast("Mission", r.error || "Didn't work", "high"); refreshMissions(); });
  const pct = Math.round((Math.min(m.step, m.max_steps) / Math.max(1, m.max_steps)) * 100);
  const answer = h("input", { class: "field", placeholder: m.status === "waiting" ? "Your answer…" : m.status === "done" ? "Ask a follow-up (reopens it)…" : "Steer it: new instructions…", "data-mission": String(m.id),
    onkeydown: (e) => { if (e.key === "Enter" && answer.value.trim()) act("steer", { note: answer.value.trim() }); } });
  const isOpen = UI.open.has(m.id);
  const btns = [];
  if (["queued", "running"].includes(m.status)) btns.push(h("button", { class: "btn small", onclick: () => act("pause") }, "Pause"));
  if (["paused", "failed"].includes(m.status)) btns.push(h("button", { class: "btn small", onclick: () => act("resume") }, "Resume"));
  if (["queued", "running", "paused", "waiting"].includes(m.status)) btns.push(h("button", { class: "btn small", onclick: () => act("stop") }, "Stop"));
  btns.push(h("button", { class: "btn small", title: "Open this mission's conversation and take over", onclick: () => C.switchSession?.(m.session_id) }, "Open chat"));
  btns.push(h("button", { class: "btn small", "aria-expanded": String(isOpen), onclick: () => { isOpen ? UI.open.delete(m.id) : UI.open.add(m.id); refreshMissions(); } }, isOpen ? "Hide steps" : "Steps"));
  if (["done", "stopped", "failed"].includes(m.status)) btns.push(h("button", { class: "btn small danger", onclick: () => act("delete") }, "Remove"));
  return h("article", { class: `mis-card s-${cls}` },
    h("div", { class: "mis-top" }, h("b", { class: "mis-title", title: m.goal }, m.title), h("span", { class: `mis-pill p-${cls}` }, label)),
    h("div", { class: "mis-meta tiny" }, `${m.agent} · step ${Math.min(m.step, m.max_steps)}/${m.max_steps} · ${timeAgo ? timeAgo(m.updated) : ""}`),
    h("div", { class: "mis-bar" }, h("i", { style: `width:${pct}%` })),
    m.status === "waiting" ? h("p", { class: "mis-q" }, "❓ ", m.question) : null,
    m.status === "done" && m.result ? h("p", { class: "mis-res" }, m.result.length > 280 ? m.result.slice(0, 280) + "…" : m.result) : null,
    m.error && m.status !== "done" ? h("p", { class: "tiny mis-err" }, m.error) : null,
    !["done", "waiting"].includes(m.status) && m.last ? h("p", { class: "tiny mis-last" }, m.last) : null,
    ["stopped", "failed"].includes(m.status) ? null : answer,
    h("div", { class: "mis-btns" }, ...btns),
    isOpen ? h("ol", { class: "mis-log" }, ...m.log.map((e) => h("li", { class: `k-${e.kind}` },
      h("span", { class: "tiny" }, e.step ? `Step ${e.step}` : e.kind), " ", e.text))) : null);
}

// ═══════════════════════════ Forward to Edwin ═══════════════════════════
const ICON = { event: "📅", reminder: "⏰", contact: "👤", note: "📝" };

async function refreshIntake() {
  const tile = $("#tile-intake");
  if (!tile) return;
  let d;
  try { d = await api("/api/intake"); } catch { return; }
  const keep = tile.querySelector("textarea")?.value || "";
  tile.innerHTML = "";
  const text = h("textarea", { class: "field", rows: 2, placeholder: "Paste a message, confirmation email or address — or drop / paste a screenshot or photo here", "aria-label": "Forward something to Edwin" });
  text.value = keep;
  const file = h("input", { type: "file", accept: "image/*", multiple: true, hidden: true, onchange: () => send([...file.files]) });
  const status = h("p", { class: "tiny" });
  const send = async (files = []) => {
    if (!text.value.trim() && !files.length) return;
    status.textContent = "Edwin is reading it…";
    const fd = new FormData();
    fd.append("text", text.value);
    fd.append("person", who());
    files.slice(0, 4).forEach((f) => fd.append("files", f, f.name || "pasted.png"));
    const r = await fetch("/api/intake", { method: "POST", body: fd, credentials: "same-origin" }).then((x) => x.json()).catch((e) => ({ error: e.message }));
    if (r.ok) { text.value = ""; status.textContent = ""; }
    else status.textContent = r.error || "Edwin couldn't read that.";
    refreshIntake();
  };
  const drop = h("div", { class: "intake-drop" }, text,
    h("div", { class: "row", style: "gap:8px" },
      h("button", { class: "btn small", onclick: () => file.click(), title: "Choose a photo or screenshot" }, "Add picture"),
      h("button", { class: "btn small primary", onclick: () => send() }, "Send to Edwin")), file, status);
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("over"); send([...e.dataTransfer.files].filter((f) => f.type.startsWith("image/"))); });
  text.addEventListener("paste", (e) => {
    const imgs = [...(e.clipboardData?.files || [])].filter((f) => f.type.startsWith("image/"));
    if (imgs.length) { e.preventDefault(); send(imgs); }
  });
  const email = d.email?.length && d.email_on ? h("p", { class: "tiny" }, "Or forward email to ", h("b", {}, d.email[0]), d.email.length > 1 ? ` (or +edwin on your other Gmail)` : "", ", or label it “Edwin” in Gmail.") : null;
  tile.append(h("h2", {}, "Forward to Edwin", h("span", { class: "sub" }, "events · reminders · contacts")), drop);
  if (email) tile.append(email);
  tile.append(h("div", { class: "intake-list" }, ...(d.items || []).filter((r) => r.status !== "dismissed").slice(0, 5).map(record)));
}

function record(r) {
  const act = (action, index) => api(`/api/intake/${r.id}`, { method: "POST", body: { action, index, person: who() } })
    .then((x) => { if (!x.ok) toast("Forward to Edwin", x.error || "Didn't work", "high"); refreshIntake(); });
  const head = h("div", { class: "intake-head tiny" },
    h("span", {}, `${{ email: "Email", share: "Phone", hud: "Sent" }[r.source] || r.source}${r.subject ? ": " + r.subject : ""} · ${timeAgo ? timeAgo(r.received) : ""}`),
    h("button", { class: "icon-btn small", title: "Dismiss", "aria-label": "Dismiss", onclick: () => act("dismiss") }, "×"));
  if (r.status === "reading") return h("div", { class: "intake-rec" }, head, h("p", { class: "tiny" }, "Reading…"));
  if (r.status === "failed") return h("div", { class: "intake-rec" }, head, h("p", { class: "tiny mis-err" }, r.error || "Couldn't read it."));
  if (r.status === "empty" || !r.items.length) return h("div", { class: "intake-rec" }, head, h("p", { class: "tiny" }, "Nothing to save found in that."));
  const pending = r.items.filter((it) => it.state === "new").length;
  return h("div", { class: "intake-rec" }, head,
    h("ul", { class: "intake-items" }, ...r.items.map((it, i) => h("li", { class: `st-${it.state}` },
      h("span", { class: "ico", "aria-hidden": "true" }, ICON[it.kind] || "•"),
      h("span", { class: "txt", title: it.result || "" }, it.summary, it.state === "failed" ? h("small", {}, ` — ${it.result}`) : null),
      it.state === "new" ? h("button", { class: "btn small", onclick: (e) => { e.target.disabled = true; act("add", i); } }, "Add")
        : it.state === "added" ? h("span", { class: "ok tiny" }, "Added ✓") : it.state === "failed" ? h("button", { class: "btn small", onclick: () => act("add", i) }, "Retry") : null))),
    pending > 1 ? h("button", { class: "btn small primary", onclick: (e) => { e.target.disabled = true; act("add"); } }, `Add all ${pending}`) : null);
}
