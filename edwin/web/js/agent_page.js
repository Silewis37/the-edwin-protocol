// One agent's own page (/agent/<name>): its reactor, its colours, its own conversation. Install it as its own app.
// Chatting here never changes which agent is active on the main HUD.
import { $, h, api, toast } from "./ui.js";
import { md } from "./md.js";
import { Reactor } from "./reactor.js";

const slug = decodeURIComponent(location.pathname.split("/")[2] || "").toLowerCase();
const LS = {
  get: (k, d) => { try { const v = localStorage.getItem("edwin." + k); return v == null ? d : JSON.parse(v); } catch { return d; } },
};
const profile = LS.get("profile", "") || "";
const SESSION = "ag-" + slug + (profile ? "-" + profile.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") : "");
const S = { ws: null, turns: {}, busy: false, connected: false, retry: 0, agent: null };
const rgbOf = (hex) => { const m = /^#?([0-9a-f]{6})$/i.exec(hex || ""); if (!m) return null; const n = parseInt(m[1], 16); return [n >> 16, (n >> 8) & 255, n & 255]; };
const reactor = new Reactor($("#ap-canvas"), {});

function theme(a) {
  const ice = a.color || "#8FE3FF", rgb = rgbOf(ice) || [143, 227, 255];
  const root = document.documentElement.style;
  root.setProperty("--ice", ice);
  root.setProperty("--ice-rgb", rgb.join(", "));
  if (a.core) root.setProperty("--arc", a.core);
  reactor.theme = { ice: rgb, arc: rgbOf(a.core) || [232, 251, 255], style: a.reactor || "rings", glow: 1 };
  $("#theme-color").content = ice;
  const base = `/api/agents/${a.slug}`;
  $("#icon").href = `${base}/icon.svg`;
  $("#touch-icon").href = `${base}/icon.png`;
  $("#manifest").href = `/agent/${a.slug}/manifest.webmanifest`;
  $("#ap-icon").src = `${base}/icon.svg`;
  $("#ap-name").textContent = a.label;
  $("#ap-sub").textContent = a.name ? `${a.assistant}'s ${a.name.toLowerCase()} agent` : `${a.assistant} himself`;
  document.title = a.label;
  $("#ap-input").placeholder = `Message ${a.label}`;
}

function setVisual() {
  const st = !S.connected ? "offline" : S.busy ? "thinking" : "idle";
  reactor.setState(st);
  $("#ap-state").textContent = !S.connected ? "OFFLINE" : S.busy ? "THINKING" : "READY";
  $("#ap-dot").classList.toggle("on", S.connected);
}

// ── messages ──
const msgs = $("#ap-msgs");
function scroll() { msgs.scrollTop = msgs.scrollHeight; }
function emptyNote() {
  if (msgs.children.length) return;
  msgs.append(h("p", { class: "ap-empty" }, `This is ${S.agent.label}'s own conversation. Ask anything — `,
    `${S.agent.label} can also hand work to the rest of the team.`));
}
function addUser(text) {
  $(".ap-empty")?.remove();
  msgs.append(h("div", { class: "msg user" }, h("div", { class: "who" }, profile || "You"), h("div", { class: "body", html: md(text) })));
  scroll();
}
function startTurn(id) {
  $(".ap-empty")?.remove();
  const body = h("div", { class: "body streaming" });
  const tools = h("div", { class: "ap-tool" });
  const el = h("div", { class: "msg edwin" }, h("div", { class: "who" }, S.agent.label), tools, body);
  msgs.append(el);
  S.turns[id] = { el, body, tools, text: "" };
  scroll();
}
function delta(id, text) {
  const t = S.turns[id] || (startTurn(id), S.turns[id]);
  t.text += text;
  t.body.innerHTML = md(t.text.split("\n---")[0]);
  scroll();
}
function endTurn(m) {
  const t = S.turns[m.turn];
  S.busy = false; setVisual();
  if (!t) return;
  t.body.classList.remove("streaming");
  if (m.text && !t.text.trim()) t.text = m.text;
  t.body.innerHTML = md(t.text || (m.cancelled ? "_Stopped._" : ""));
  t.tools.textContent = "";
  scroll();
}

async function history() {
  try {
    const d = await api(`/api/sessions/${encodeURIComponent(SESSION)}/messages`);
    for (const m of d.messages || []) {
      if (m.role === "user") addUser(m.text.replace(/^\[[^\]]*\]\s*/g, "").replace(/^\(.*?\)\n/s, ""));
      else { const id = "h" + Math.random(); startTurn(id); S.turns[id].text = m.text; endTurn({ turn: id }); }
    }
  } catch {}
  emptyNote();
}

// ── connection ──
function send(m) { if (S.ws && S.ws.readyState === 1) S.ws.send(JSON.stringify(m)); }
function connect() {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws?kind=hud`);
  S.ws = ws;
  ws.onopen = () => {
    S.connected = true; S.retry = 0; setVisual();
    send({ type: "hello", session: SESSION, voice_out: false, speak_typed: false, profile });
  };
  ws.onclose = () => { S.connected = false; setVisual(); setTimeout(connect, Math.min(15000, 800 * 2 ** S.retry++)); };
  ws.onmessage = (ev) => {
    let m; try { m = JSON.parse(ev.data); } catch { return; }
    switch (m.type) {
      case "turn_start": if (!m.internal && m.text) addUser(m.text); startTurn(m.turn); S.busy = true; setVisual(); break;
      case "thinking": S.busy = true; setVisual(); break;
      case "delta": delta(m.turn, m.text); break;
      case "tool_start": case "tool_running": if (S.turns[m.turn]) S.turns[m.turn].tools.textContent = `· ${String(m.name || "").replace(/_/g, " ")}…`; break;
      case "turn_end": endTurn(m); break;
      case "error": toast(S.agent.label, m.message, "high"); S.busy = false; setVisual(); break;
      case "confirm_request": showConfirm(m); break;
      case "confirm_closed": if ($("#confirm").dataset.id === m.id) $("#confirm").hidden = true; break;
      case "notification": toast(m.title, m.body, m.priority); break;
      case "status": if ("standby" in m) reactor.setState(m.standby ? "offline" : "idle"); break;
      case "modes": load(true); break;
    }
  };
}
function showConfirm(m) {
  const box = $("#confirm");
  box.dataset.id = m.id;
  $("#confirm-title").textContent = m.title;
  $("#confirm-detail").textContent = m.detail;
  box.hidden = false;
  $("#confirm-yes").focus();
}
function answer(ok) { send({ type: "confirm", id: $("#confirm").dataset.id, approved: ok }); $("#confirm").hidden = true; }
$("#confirm-yes").onclick = () => answer(true);
$("#confirm-no").onclick = () => answer(false);

// ── composer + browser speech ──
const input = $("#ap-input");
function autosize() { input.style.height = "auto"; input.style.height = Math.min(160, input.scrollHeight) + "px"; }
input.addEventListener("input", autosize);
input.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); $("#ap-form").requestSubmit(); } });
$("#ap-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text || !S.connected) return;
  send({ type: "chat", text });
  input.value = ""; autosize();
});
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
if (!SR) $("#ap-mic").hidden = true;
else $("#ap-mic").onclick = () => {
  const r = new SR(); r.lang = navigator.language || "en-US"; r.interimResults = false;
  $("#ap-mic").classList.add("on");
  r.onresult = (e) => { const t = e.results[0][0].transcript; if (t) send({ type: "chat", text: t }); };
  r.onend = () => $("#ap-mic").classList.remove("on");
  r.start();
};

async function load(again = false) {
  try {
    S.agent = await api(`/api/agents/${encodeURIComponent(slug)}`);
  } catch (e) {
    $("#ap-msgs").append(h("div", { class: "ap-login" }, h("p", {}, e.status === 401
      ? "Sign in to Edwin first: open the HUD, unlock it, then come back to this page."
      : "There's no agent by that name."), h("a", { class: "btn primary", href: "/" }, "Open the HUD")));
    $("#ap-state").textContent = "SIGNED OUT";
    return;
  }
  theme(S.agent);
  if (again) return;
  await history();
  setVisual();
  connect();
}
setVisual();
load();
