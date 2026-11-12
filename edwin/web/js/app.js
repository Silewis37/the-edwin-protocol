// Edwin HUD controller.
import { md, esc } from "./md.js";
import { $, $$, h, api, toast, spark, chart, timeAgo } from "./ui.js";
import { Mic, Player, BrowserSTT, chime } from "./audio.js";
import { Reactor } from "./reactor.js";
import { openSettings } from "./settings.js";
import { setSpeaker, contactsChanged, showVerify } from "./people_ui.js";
import { applyBrand } from "./brand.js";
import { showUpdating, resumeIfUpdating } from "./updating.js";
import { startDashboard, dashboardNudge } from "./dashboard.js";
import { initHud, openHudEditor, reloadHud, getHud, DEFAULT_QUICK } from "./hud_custom.js";
import { loadModes, activeMode, switchMode, setAgentsState } from "./widgets_ui.js";
import { initMissions, onEvent as missionsEvent } from "./missions_ui.js";
import { initExtras, onEvent as extrasEvent, startLive, stopLive, liveActive, callExtras, callLine } from "./extras_ui.js";

const LS = {
  get: (k, d) => { try { const v = localStorage.getItem("edwin." + k); return v == null ? d : JSON.parse(v); } catch { return d; } },
  set: (k, v) => { try { localStorage.setItem("edwin." + k, JSON.stringify(v)); } catch {} },
};

const S = {
  ws: null, clientId: null, connected: false, retry: 0,
  session: LS.get("session", "main"),
  micMode: LS.get("micMode", "off"),
  voiceOut: LS.get("voiceOut", true),
  deep: false,
  profile: LS.get("profile", ""),
  state: null,
  turns: {},           // turn id → { el, body, text, tools: Map }
  current: null,
  attachments: [],
  speaking: false, busy: false, listening: false,
};

const reactor = new Reactor($("#reactor"));
const player = new Player({
  onStart: () => { S.speaking = true; setVisual(); },
  onIdle: () => {
    const was = S.speaking; S.speaking = false; setVisual();
    if (was) { mic.quietUntil = performance.now() + 900; send({ type: "speech_done" }); }   // let the room's echo die down
    if (player.gain) player.gain.gain.value = 1;
  },
});
const mic = new Mic({
  onUtterance: (pcm16, secs) => onUtterance(pcm16, secs),
  onLevel: (v) => { if (!Number.isFinite(v)) return; $("#mic-level").style.height = `${Math.round(v * 100)}%`; if (S.listening && !S.speaking) reactor.setLevel(v); },
  onSpeechStart: () => { if (S.speaking && player.gain) player.gain.gain.value = 0.25; },
});
mic.playbackLevel = () => player.level();
mic.onDoubleClap = () => { if (S.standby && setting("clap_wake", true)) { chime?.("tick"); send({ type: "clap" }); } };
mic.isPlaying = () => player.playing || (typeof speechSynthesis !== "undefined" && speechSynthesis.speaking);
mic.prefs = { ...mic.prefs, ...LS.get("micPrefs", {}) };
mic.onFallback = () => toast("Microphone not found", "Your chosen microphone isn't connected, so the default one is being used. Change it in Settings → Voice.", "high", 9000);
player.sinkId = LS.get("speakerId", "");
mic.onState = (running) => {
  if (S.micMode !== "off" && mic.ctx && !running) {
    $("#caption").innerHTML = `<span class="heard">Click anywhere to start the microphone.</span>`;
  } else if (running && /start the microphone/.test($("#caption").textContent)) $("#caption").textContent = "";
};
mic.onTrackProblem = (what) => toast("Microphone " + what,
  what === "ended" ? "The microphone was disconnected. Pick it again in Settings → Voice." :
  "Windows or another app muted the microphone (check its mute switch, or close apps using it exclusively).", "high", 10000);
// Any click or key press un-pauses audio (browsers require a user gesture).
["pointerdown", "keydown", "touchstart"].forEach((ev) => document.addEventListener(ev, () => { mic.resume(); player.unlock(); }, { capture: true, passive: true }));
let browserSTT = null;

// ── boot ─────────────────────────────────────────────────────────
async function boot() {
  const who = await api("/api/whoami").catch(() => ({ ok: false }));
  if (!who.ok) return showLogin();
  $("#login").hidden = true;
  $("#app").hidden = false;
  await refreshState();
  if (setting("new_chat_on_open", true)) startFreshChat("open");
  else if (setting("new_chat_daily", true) && LS.get("sessionDay", today()) !== today()) startFreshChat("midnight");
  if (!LS.get("sessionDay", "")) LS.set("sessionDay", today());
  wireUI();
  watchMidnight();
  connect();
  startDashboard();
  initExtras(ctx);
  initMissions(ctx);
  initHud(ctx);
  $("#btn-hud").onclick = () => openHudEditor();
  resumeIfUpdating();
  loadHistory();
  setMicMode(S.micMode, true);
  setInterval(tickClock, 1000); tickClock();
  startLocationSharing();
  if ("serviceWorker" in navigator) { /* intentionally none: always fresh */ }
}

function showLogin() {
  $("#login").hidden = false;
  $("#login-form").onsubmit = async (e) => {
    e.preventDefault();
    try {
      await api("/api/login", { method: "POST", body: { token: $("#login-token").value.trim() } });
      location.reload();
    } catch { $("#login-err").textContent = "That token didn't work. Run `edwin token` on the Edwin machine to see it."; }
  };
}

// ── websocket ────────────────────────────────────────────────────
function connect() {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  const ws = new WebSocket(`${proto}://${location.host}/ws?kind=hud`);
  S.ws = ws;
  ws.onopen = async () => {
    S.connected = true; S.retry = 0;
    $("#link-dot").classList.add("on");
    // Edwin restarted while this window stayed open → fresh chat too
    try {
      const hv = await (await fetch("/health", { cache: "no-store" })).json();
      if (S.boot && hv.boot && hv.boot !== S.boot && setting("new_chat_on_open", true)) { startFreshChat("restart"); loadHistory(); }
      S.boot = hv.boot || S.boot;
    } catch { /* keep going */ }
    send({ type: "hello", session: S.session, voice_out: S.voiceOut, speak_typed: S.voiceOut, profile: S.profile, computer: LS.get("computer", ""), greet: true });
    setVisual();
  };
  ws.onmessage = (e) => { try { onEvent(JSON.parse(e.data)); } catch (err) { console.error(err); } };
  ws.onclose = (e) => {
    S.connected = false; $("#link-dot").classList.remove("on"); setVisual();
    if (e.code === 4401) return showLogin();
    setTimeout(connect, Math.min(15000, 800 * 2 ** S.retry++));
  };
  setInterval(() => send({ type: "ping" }), 25000);
}
function send(m) { if (S.ws && S.ws.readyState === 1) S.ws.send(JSON.stringify(m)); }

// ── events from Edwin ────────────────────────────────────────────
let refreshTimer = null;
function refreshSoon() { clearTimeout(refreshTimer); refreshTimer = setTimeout(refreshState, 400); }

function onEvent(m) {
  switch (m.type) {
    case "welcome": S.clientId = m.client_id; break;
    case "turn_start": {
      if (!m.internal && m.text) addUser(m.text, m.speaker, m.source);
      if (!m.internal && m.speaker) setSpeaker(m.speaker, m.role);
      S.nextAssistant = m.assistant || "";
      startTurn(m.turn);
      S.busy = true; setVisual();
      break;
    }
    case "thinking": S.busy = true; setVisual(); break;
    case "delta": appendDelta(m.turn, m.text); break;
    case "tool_start": toolLine(m.turn, m.id, m.name, m.server ? "searching…" : "", m.server); break;
    case "tool_input": toolInput(m.turn, m.id, m.input); break;
    case "tool_running": toolLine(m.turn, m.id, m.name, describeInput(m.name, m.input)); break;
    case "tool_result": toolDone(m); break;
    case "turn_end": endTurn(m); dashboardNudge(); if (S.modelOverride) { S.modelOverride = false; setTimeout(() => refreshState(), 4000); } break;
    case "error": toast("Edwin", m.message, "high"); break;
    case "audio": if (S.voiceOut) player.enqueueAudio(m.data, m.seq); captionSpeak(m.text); break;
    case "speak_text": if (S.voiceOut) player.enqueueText(m.text, m.seq); captionSpeak(m.text); break;
    case "speech_end": player.endTurn(); break;
    case "stopped": player.stop(); break;
    case "heard": onHeard(m); break;
    case "meeting_line": transcriptLine(m.speaker, m.text); onHeard({ ...m, mode: "meeting" }); break;
    case "dictation": transcriptLine(null, m.text); break;
    case "wake": chime("wake"); $("#caption").innerHTML = `<span class="heard">Listening…</span>`; break;
    case "voice_error": toast("Voice", m.message, "high"); break;
    case "confirm_request": showConfirm(m); break;
    case "confirm_closed": if ($("#confirm").dataset.id === m.id) $("#confirm").hidden = true; break;
    case "display": showCard(m.card); break;
    case "browser_frame": showBrowser(m); break;
    case "client_action": clientAction(m); break;
    case "notification": toast(m.title, m.body, m.priority); refreshSoon(); dashboardNudge(); break;
    case "file": fileChip(m); break;
    case "cleared": $("#messages").innerHTML = ""; toast("Clean slate", "This conversation's context was cleared."); break;
    case "memory": toast("Remembered", m.content, "normal", 3500); break;
    case "suggestions": showSuggestions(m); break;
    case "protocol": $("#caption").textContent = `${cap(m.name)} protocol engaged.`; break;
    case "usage": renderPower(m); break;
    case "brief": case "automations": extrasEvent(m); break;
    case "missions": case "intake": missionsEvent(m); break;
    case "hud": reloadHud(); break;
    case "mode": case "modes": loadModes(); break;
    case "thread_opened": followThread(m.thread_id, m.ts); break;
    case "status": if ("lockdown" in m) $("#chip-lockdown").hidden = !m.lockdown; if ("standby" in m) setStandby(m.standby); if ("privacy" in m) { $("#chip-privacy").hidden = !m.privacy; if (m.privacy) setMicMode("off"); } break;
    case "call": renderCall(m); if (m.state === "ended") dashboardNudge(); break;
    case "local_pull":
      document.dispatchEvent(new CustomEvent("local_pull", { detail: m }));
      if (m.done) toast(m.error ? "Model download failed" : "Model downloaded", m.error ? `${m.model}: ${m.status}` : m.model, m.error ? "high" : "normal");
      break;
    case "model": {
      $("#chip-model").textContent = m.name; S.modelOverride = true;
      const t = S.turns[m.turn] || (startTurn(m.turn), S.turns[m.turn]);
      engineBadge(t.el, m.name);
      break;
    }
    case "update": if (m.phase === "started") showUpdating({ from: m.from }); break;
    case "audio_devices":
      // Windows' default devices changed (Audio devices plugin): follow them if Edwin uses "Default" here
      if (!mic.prefs.deviceId && mic.ctx) mic.restart();
      if (!player.sinkId) player.setSink?.("");
      break;
    case "vault_verify": showVerify(m, send); break;
    case "contacts": contactsChanged(); break;
    case "sessions": case "presence": case "metrics": case "jobs": case "people": case "settings": case "nodes": refreshSoon(); dashboardNudge(); break;
  }
}

// ── conversation rendering ───────────────────────────────────────
function userEl(text, speaker, source) {
  const who = h("div", { class: "who" }, speaker || "You", source === "voice" ? h("span", {}, "· spoken") : null);
  return h("div", { class: "msg user" }, who, h("div", { class: "body", html: md(text) }));
}
function addUser(text, speaker, source) { $("#messages").append(userEl(text, speaker, source)); scrollThread(); }
// which AI wrote this reply: "Local · qwen3.5:9b" or "Claude · claude-sonnet-…"
function engineBadge(el, name) {
  if (!el || !name) return;
  const who = el.querySelector(".who");
  who.querySelector(".engine")?.remove();
  const local = name.startsWith("Local");
  const label = local ? name : name.replace(/^Claude · claude-/, "Claude · ").replace(/-\d{8}$/, "");
  who.append(h("span", { class: `engine ${local ? "local" : "claude"}`, title: local ? "Answered by your local model through Ollama" : "Answered by Claude (Anthropic's cloud)" }, label));
}
function startTurn(id) {
  const tools = h("div", { class: "tools" });
  const body = h("div", { class: "body streaming" });
  const name = S.nextAssistant || S.state?.settings?.assistant_name || "Edwin";
  const el = h("div", { class: "msg edwin" }, h("div", { class: "who" }, name), tools, body);
  $("#messages").append(el);
  S.turns[id] = { el, body, tools, text: "", toolEls: new Map(), sources: new Map() };
  S.current = id;
  scrollThread();
}
let renderQueued = new Set();
function appendDelta(id, text) {
  const t = S.turns[id] || (startTurn(id), S.turns[id]);
  t.text += text;
  if (!renderQueued.has(id)) {
    renderQueued.add(id);
    requestAnimationFrame(() => { renderQueued.delete(id); t.body.innerHTML = md(t.text); scrollThread(); });
  }
  // live caption: the spoken part (before ---)
  if (!S.voiceOut) $("#caption").textContent = t.text.split("\n---")[0].slice(-220);
}
function endTurn(m) {
  const t = S.turns[m.turn];
  S.busy = false;
  $$(".msg .retry").forEach((b) => b.remove());
  if (t && !m.cancelled) t.el.querySelector(".who").append(h("button", { class: "retry", title: "Regenerate this answer", onclick: () => { t.el.remove(); send({ type: "retry" }); } }, "Retry"));
  if (t) {
    t.body.classList.remove("streaming");
    if (m.text && !t.text.trim()) t.text = m.text;
    t.body.innerHTML = md(t.text || (m.cancelled ? "_Stopped._" : ""));
    if (t.sources.size) {
      const box = h("div", { class: "sources" });
      for (const [url, title] of t.sources) box.append(h("a", { href: url, target: "_blank", rel: "noopener", title: url }, title || new URL(url).hostname));
      t.el.append(box);
    }
  }
  if (!S.speaking) $("#caption").textContent = (m.text || "").split("\n---")[0].slice(0, 260);
  setVisual(); scrollThread();
}
function toolLine(turn, id, name, detail, server) {
  const t = S.turns[turn] || (startTurn(turn), S.turns[turn]);
  let el = t.toolEls.get(id);
  const label = TOOL_LABELS[name] || name.replace(/_/g, " ");
  if (!el) {
    el = h("div", { class: "tool" }, h("span", { class: "dot" }), h("span", { class: "label" }, label), h("span", { class: "detail" }, detail || ""));
    t.toolEls.set(id, el); t.tools.append(el);
  } else if (detail) el.querySelector(".detail").textContent = detail;
  scrollThread();
}
function toolInput(turn, id, input) {
  const t = S.turns[turn]; const el = t?.toolEls.get(id);
  if (!el || !input) return;
  const d = input.query || input.url || input.action && `${input.action} ${input.url || input.element || ""}` || "";
  if (d) el.querySelector(".detail").textContent = String(d).slice(0, 90);
}
function toolDone(m) {
  const t = S.turns[m.turn]; const el = t?.toolEls.get(m.id);
  if (el) {
    el.classList.add(m.is_error ? "err" : "done");
    if (m.results?.length) {
      const n = m.results.length;
      el.querySelector(".detail").textContent = m.name === "web_search" ? `${el.querySelector(".detail").textContent} · ${n} result${n === 1 ? "" : "s"}` : (m.results[0].title || "").slice(0, 80);
      for (const r of m.results) if (r.url) t.sources.set(r.url, r.title);
    } else if (m.is_error && m.preview) el.querySelector(".detail").textContent = m.preview.slice(0, 120);
    if (m.display) showCard(m.display);
  }
}
const TOOL_LABELS = {
  web_search: "Searching the web", web_fetch: "Reading a page", browser: "Using the browser", weather: "Checking the weather",
  python_run: "Running analysis", memory_save: "Remembering", gmail_search: "Checking mail", calendar_list: "Checking the calendar",
  quickbooks_report: "Pulling a QuickBooks report", quickbooks_query: "Looking in QuickBooks", sports_scores: "Getting scores",
  stock_quote: "Checking markets", news_headlines: "Scanning headlines", track_log: "Logging data", track_query: "Analysing a metric",
  reminder_set: "Setting a reminder", protocol_run: "Engaging protocol", vpn: "Switching VPN", system_status: "Running diagnostics",
  http_request: "Calling an API", api_catalog_search: "Searching the API catalogue", presence_status: "Checking presence", locate_phone: "Locating your phone", location_history: "Checking where you've been", place_set: "Saving the place",
};
function describeInput(name, i = {}) {
  if (!i) return "";
  return String(i.query || i.location || i.url || i.league || i.symbols || i.name || i.metric || i.action || "").slice(0, 90);
}
function scrollThread() { const m = $("#messages"); m.scrollTop = m.scrollHeight; }
function fileChip(m) {
  const t = S.turns[S.current];
  const a = h("a", { class: "file-chip", href: `/api/files/${m.path}`, download: m.name }, `⤓ ${m.name} (${Math.max(1, Math.round(m.size / 1024))} KB)`);
  (t?.el || $("#messages")).append(a);
}

function historyNodes(msgs) {
  const box = document.createDocumentFragment();
  for (const m of msgs) {
    if (m.role === "user") box.append(userEl(m.text.replace(/^\[[^\]]{1,40}\]\s*/, ""), m.speaker));
    else {
      const prev = box.lastElementChild;
      if (prev?.classList.contains("edwin")) { prev.querySelector(".body").insertAdjacentHTML("beforeend", md(m.text)); if (m.engine && !prev.querySelector(".engine")) engineBadge(prev, m.engine); continue; }
      const el = h("div", { class: "msg edwin" }, h("div", { class: "who" }, m.speaker || S.state?.settings?.assistant_name || "Edwin"), h("div", { class: "body", html: md(m.text) }));
      box.append(el);
      if (m.engine) engineBadge(el, m.engine);
    }
  }
  return box;
}
// The chat title; a chat an agent call-out opened shows that agent's colour in front.
function threadTitle() {
  const sess = (S.state?.sessions || []).find((s) => s.id === S.session);
  const el = $("#session-title");
  el.textContent = S.session.startsWith("tmp-") ? "Temporary chat" : sess?.title || "Conversation";
  const ag = sess?.meta?.agent && (S.state?.settings?.personas || []).find((p) => p.name === sess.meta.agent);
  el.style.removeProperty("--agent");
  el.classList.toggle("agent-thread", !!ag);
  if (ag) { el.style.setProperty("--agent", ag.color || "var(--arc)"); el.title = `${ag.agent || ag.name}'s chat`; } else el.removeAttribute("title");
  return sess;
}
async function loadHistory() {
  try {
    const d = await api(`/api/sessions/${encodeURIComponent(S.session)}/messages`);
    $("#messages").innerHTML = "";
    $("#messages").append(historyNodes(d.messages));
    const sess = threadTitle();
    renderPersonas(sess?.meta || {});
    scrollThread();
  } catch {}
}
// An agent call-out ("Forge, run the tests") moved this HUD's conversation to another chat on the server.
// Its turn is already on the way, so keep whatever streams in and put the chat's earlier messages above it.
async function followThread(id, ts) {
  if (!id || id === S.session) return;
  LS.set("sessionDay", today());
  S.session = id; LS.set("session", id);
  $("#pane-thread").classList.remove("temp");
  $("#btn-temp").setAttribute("aria-pressed", "false");
  $("#messages").innerHTML = "";
  try {
    const [d] = await Promise.all([api(`/api/sessions/${encodeURIComponent(id)}/messages`), refreshState()]);
    if (S.session !== id) return;
    const before = d.messages.filter((m) => !ts || !m.ts || m.ts < ts);
    $("#messages").prepend(historyNodes(before));
    const sess = threadTitle();
    renderPersonas(sess?.meta || {});
    scrollThread();
  } catch {}
}

// ── voice ────────────────────────────────────────────────────────
function onUtterance(pcm16, secs) {
  if (S.micMode === "off") return;
  if (!sttOnServer()) return; // browser STT path sends via onBrowserFinal
  send({ type: "audio", pcm16, mode: S.micMode });
  if (S.micMode !== "meeting" && S.micMode !== "dictate") $("#caption").innerHTML = `<span class="heard">…</span>`;
}
function sttOnServer() { return !!S.state?.stt_available; }
function onBrowserFinal(text) {
  if (!text) return;
  const u = mic.lastUtterance;
  if (u && Date.now() - u.at < 5000) {
    let s = ""; const bytes = new Uint8Array(u.pcm.buffer);
    for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    send({ type: "audio", pcm16: btoa(s), text_hint: text, mode: S.micMode });
  } else if (S.micMode === "dictate") transcriptLine(null, text);
  else send({ type: "text_voice", text, mode: S.micMode });
}
function onHeard(m) {
  if (m.text) $("#caption").innerHTML = `<span class="heard">“${esc(m.text.length > 280 ? m.text.slice(0, 280) + "…" : m.text)}”</span>`;
  const chip = $("#chip-speaker");
  if (m.mode && m.mode !== "single-user" && m.mode !== "too-short") {
    chip.textContent = m.role === "guest" ? `Guest voice (${Math.round((m.score || 0) * 100)}%)` : `${m.speaker} · ${Math.round((m.score || 0) * 100)}% match`;
    chip.className = "chip " + (m.role === "guest" ? "guest" : "known");
    setSpeaker(m.speaker, m.role);
  } else if (m.mode === "single-user") { chip.textContent = `${m.speaker}`; chip.className = "chip known"; setSpeaker(m.speaker, m.role || "owner"); }
}

function transcriptLine(speaker, text) {
  if (!text) return;
  const box = $("#transcript");
  box.append(h("p", {}, speaker ? h("b", {}, speaker + ": ") : null, text));
  box.scrollTop = box.scrollHeight;
}
function setupTranscript(mode) {
  const panel = $("#transcript-panel");
  panel.hidden = !(mode === "meeting" || mode === "dictate");
  $("#transcript-title").textContent = mode === "meeting" ? "Meeting transcript (Edwin is only listening)" : "Dictation";
  $("#transcript-end").hidden = mode !== "meeting";
}
async function setMicMode(mode, initial = false) {
  if (S.state?.privacy && mode !== "off") { toast("Privacy lockdown", "The owner has muted microphones."); mode = "off"; }
  if (S.micMode === "meeting" && mode !== "meeting" && !initial) { send({ type: "meeting_end" }); toast("Meeting ended", "Edwin is writing the summary and action items."); }
  if ((mode === "meeting" || mode === "dictate") && S.micMode !== mode) $("#transcript").innerHTML = "";
  setupTranscript(mode);
  S.micMode = mode; LS.set("micMode", mode);
  $$("#mic-modes button").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.mode === mode)));
  if (mode === "off") {
    mic.stop(); browserSTT?.stop(); S.listening = false; $("#mic").classList.remove("live");
  } else {
    try {
      player.unlock();
      await mic.start();
    } catch (e) {
      if (!initial) toast("Microphone blocked", location.protocol === "http:" && location.hostname !== "localhost"
        ? "Browsers only allow the mic on https:// or localhost. See INSTALL.md → HTTPS." : "Allow microphone access in your browser's site settings.", "high");
      S.micMode = "off"; LS.set("micMode", "off");
      $$("#mic-modes button").forEach((b) => b.setAttribute("aria-checked", String(b.dataset.mode === "off")));
      return;
    }
    mic.active = mode !== "ptt";
    S.listening = mic.active;
    $("#mic").classList.toggle("live", mic.active);
    if (!sttOnServer()) {
      browserSTT = browserSTT || new BrowserSTT(onBrowserFinal);
      if (!browserSTT.ok) toast("Speech recognition", "Install Whisper on the Edwin machine, or use Chrome/Edge for built-in recognition.", "high");
      else if (mic.active) browserSTT.start(); else browserSTT.stop();
    }
  }
  setVisual();
}

function pttDown() {
  if (S.micMode !== "ptt") return;
  player.stop(); send({ type: "stop" });
  mic.pttStart(); $("#mic").classList.add("recording"); S.listening = true; setVisual(); chime("tick");
  if (!sttOnServer() && browserSTT?.ok) browserSTT.start();
}
function pttUp() {
  if (S.micMode !== "ptt" || !mic.manual) return;
  $("#mic").classList.remove("recording"); S.listening = false; setVisual();
  mic.pttStop();
  if (!sttOnServer() && browserSTT?.ok) setTimeout(() => browserSTT.stop(), 600);
}

// Live phone call card (bottom right): dialing → ringing → on the call → ended + summary
const calls = {};
function renderCall(c) {
  let el = document.getElementById(`call-${c.id}`);
  if (!el) {
    el = h("div", { class: "call-card", id: `call-${c.id}`, role: "status", "aria-live": "polite" });
    let stack = document.getElementById("call-stack");
    if (!stack) { stack = h("div", { id: "call-stack" }); document.body.append(stack); }
    stack.append(el);
  }
  calls[c.id] = c;
  const live = !["ended", "busy", "no answer", "failed", "canceled"].includes(c.state);
  const who = c.kind === "owner" ? (c.direction === "inbound" ? "You (calling in)" : "Your phone") : (c.name || c.number);
  const mins = Math.floor((c.seconds || 0) / 60), secs = String((c.seconds || 0) % 60).padStart(2, "0");
  el.className = "call-card " + (live ? "live" : "done") + (c.needs_decision ? " decide" : "");
  el.innerHTML = "";
  el.append(...[
    h("div", { class: "call-head" }, h("span", { class: "call-state" }, c.state.toUpperCase()),
      live ? h("button", { class: "call-x", title: "Hang up", "aria-label": "Hang up", onclick: () => api("/api/phone", { method: "POST", body: { action: "hangup", id: c.id } }) }, "✕")
           : h("button", { class: "call-x", title: "Close", "aria-label": "Close", onclick: () => el.remove() }, "✕")),
    h("div", { class: "call-who" }, who), h("div", { class: "call-num" }, `${c.number}${c.state === "on the call" ? ` · ${mins}:${secs}` : ""}`),
    c.language && live ? h("div", { class: "call-num" }, `${c.language} ⇄ English`) : null,
    c.screening ? h("div", { class: "call-ask" }, "Screening an unknown caller") : null,
    ...(live ? (c.transcript || []).slice(c.screening ? -4 : -3).map((ln) => callLine(ln)) : []),
    ...(live ? callExtras(c) : []),
    !live && c.summary ? h("div", { class: "call-summary" }, c.summary) : null,
    !live && c.needs_decision ? h("div", { class: "call-ask" }, "Needs your decision — tell Edwin what to do.") : null].filter(Boolean));
  if (!live) setTimeout(() => { if (!calls[c.id] || ["ended", "busy", "no answer", "failed", "canceled"].includes(calls[c.id].state)) el.remove(); }, c.needs_decision ? 120000 : 30000);
}

function setStandby(on) {
  S.standby = !!on;
  $("#chip-standby").hidden = !S.standby;
  document.body.classList.toggle("standby", S.standby);
  $("#btn-standby")?.setAttribute("aria-pressed", String(S.standby));
  if (S.standby) player.stop();
  setVisual();
}

function setVisual() {
  setAgentsState(S.standby || !S.connected ? "offline" : "idle");    // the agents beside the reactor follow standby
  let s = "idle", label = "Ready";
  if (!S.connected) { s = "offline"; label = "Offline — reconnecting"; }
  else if (S.standby && !S.speaking) { s = "offline"; label = `Standby — say “${cap(S.state?.settings?.wake_word || "Edwin")}, wake up”`; }
  else if (S.speaking) { s = "speaking"; label = "Speaking"; }
  else if (S.busy) { s = "thinking"; label = "Thinking"; }
  else if (S.listening) {
    s = "listening";
    label = S.micMode === "wake" ? `Listening for “${cap(S.state?.settings?.wake_word || "Edwin")}”` :
      S.micMode === "meeting" ? "Recording meeting" : S.micMode === "dictate" ? "Dictating" : "Listening";
  }
  reactor.setState(s);
  if (s !== "listening") reactor.setLevel(s === "thinking" ? 0.25 : 0);
  const el = $("#reactor-state");
  el.textContent = label;
  el.className = "reactor-state " + (s === "thinking" ? "thinking" : s === "offline" || s === "idle" ? "" : "active");
  $("#stop").hidden = !(S.busy || S.speaking);
  $("#send").hidden = S.busy || S.speaking;
}
(function speakLoop() {
  requestAnimationFrame(speakLoop);
  if (S.speaking) { reactor.spectrum = player.spectrum(); const lv = player.level(); if (Number.isFinite(lv)) reactor.setLevel(Math.max(0, Math.min(1, (lv + 55) / 40))); }
  else reactor.spectrum = null;
})();
let capTimer;
function captionSpeak(text) {
  clearTimeout(capTimer);
  $("#caption").textContent = text;
  capTimer = setTimeout(() => { if (!S.speaking) $("#caption").textContent = ""; }, 12000);
}

function showSuggestions(m) {
  const t = S.turns[m.turn]; if (!t) return;
  t.el.querySelector(".suggest")?.remove();
  t.el.append(h("div", { class: "suggest" }, ...m.items.map((q) => h("button", { onclick: () => { send({ type: "chat", text: q, focus: $("#focus").value || undefined }); } }, q))));
  scrollThread();
}

// ── HUD cards ────────────────────────────────────────────────────
function showCard(card) {
  const el = h("section", { class: "panel holo-card" },
    h("h2", {}, card.title || "Display", h("button", { class: "icon-btn small holo-close", "aria-label": "Dismiss", onclick: () => el.remove() }, "×")));
  if (card.chart) el.append(chart(card.chart));
  if (card.image_url) el.append(h("img", { src: card.image_url, alt: card.title || "" }));
  if (card.audio_url) el.append(h("audio", { src: card.audio_url, controls: true, preload: "metadata" }), h("a", { href: card.audio_url, download: "" }, "Download"));
  if (card.artifact) {
    const frame = h("iframe", { sandbox: "allow-scripts allow-forms allow-modals", title: card.title || "Artifact", style: `height:${card.height || 420}px` });
    fetch(`/api/files/${card.artifact}`).then((r) => r.text()).then((html) => frame.srcdoc = html);
    el.append(frame, h("div", { class: "row", style: "margin-top:6px" },
      h("button", { class: "btn small", onclick: () => { const w = window.open("", "_blank"); fetch(`/api/files/${card.artifact}`).then((r) => r.text()).then((html) => { w.document.open(); w.document.write(html); w.document.close(); }); } }, "Open full screen"),
      h("a", { class: "btn small", href: `/api/files/${card.artifact}`, download: "" }, "Download")));
  }
  if (card.table?.columns) {
    const t = `| ${card.table.columns.join(" | ")} |\n|${card.table.columns.map(() => "---").join("|")}|\n` +
      (card.table.rows || []).map((r) => `| ${r.map((c) => String(c ?? "")).join(" | ")} |`).join("\n");
    el.append(h("div", { class: "body", html: md(t) }));
  }
  if (card.markdown) el.append(h("div", { class: "body", html: md(card.markdown) }));
  const holo = $("#holo");
  holo.prepend(el);
  while (holo.children.length > 4) holo.lastChild.remove();
}
function showBrowser(m) {
  $("#browser-panel").hidden = false;
  $("#browser-frame").src = m.image;
  const a = $("#browser-url"); a.textContent = m.url; a.href = m.url;
}
function clientAction(m) {
  if (m.action === "open_url") { const w = window.open(m.url, "_blank", "noopener"); if (!w) toast("Pop-up blocked", `Edwin tried to open ${m.url}`, "high"); }
  else if (m.action === "copy") navigator.clipboard?.writeText(m.text).then(() => toast("Copied to your clipboard"));
  else if (m.action === "lock_hud") { setMicMode("off"); toast("HUD locked", "You walked away, so the microphone was turned off."); }
}

// ── confirmations ────────────────────────────────────────────────
function showConfirm(m) {
  const box = $("#confirm");
  box.dataset.id = m.id;
  $("#confirm-title").textContent = m.title;
  $("#confirm-detail").textContent = m.detail;
  box.hidden = false;
  chime("tick");
  $("#confirm-yes").focus();
}
function answerConfirm(ok) { send({ type: "confirm", id: $("#confirm").dataset.id, approved: ok }); $("#confirm").hidden = true; }

// ── rail ─────────────────────────────────────────────────────────
async function refreshState() {
  try { S.state = await api("/api/state"); } catch (e) { if (e.status === 401) return showLogin(); return; }
  const st = S.state;
  applyBrand(st.settings);
  if (st.version) $("#brand-version").textContent = `v${st.version}`;
  if (st.settings.local_mode === "local" && st.settings.local_model) $("#chip-model").textContent = `Local · ${st.settings.local_model}`;
  else $("#chip-model").textContent = st.settings.model.replace("claude-", "").replace(/-(\d+)-(\d+)$/, " $1.$2").replace(/^./, (c) => c.toUpperCase());
  $("#chip-privacy").hidden = !st.privacy;
  $("#chip-lockdown").hidden = !st.lockdown;
  setStandby(!!st.standby);
  renderPresence(st.presence); renderPower(st.usage); renderMetrics(st.metrics); renderJobs(st.jobs);
  if (S.session && $("#session-title")) threadTitle();
  if (!st.settings.anthropic_api_key && !refreshState.nagged) {
    refreshState.nagged = true;
    toast("One step left", "Add your Anthropic API key in Settings → General to bring Edwin online.", "high", 12000);
  }
}
function renderPresence(devs) {
  const box = $("#presence-mini");
  if (!devs?.length) { box.innerHTML = `<p class="empty">Add your phones in Settings → Presence.</p>`; return; }
  box.innerHTML = "";
  for (const d of devs) {
    box.append(h("div", { class: "dev" }, h("span", { class: "dev-name" }, d.name),
      h("span", { class: `dev-zone z-${d.zone}` }, cap(d.zone)),
      h("span", { class: "dev-dist" }, (d.zone === "away" || d.zone === "unknown") && (d.state?.place || d.state?.city)
        ? [d.state.place, d.state.city].filter(Boolean).join(" · ")
        : d.summary.split(" · ").slice(1).join(" · ") || (d.owner ? d.owner : ""))));
  }
}
function renderPower(u) {
  if (!u) return;
  const pct = Math.round((u.power ?? 1) * 100);
  const f = $("#power-fill"); f.style.width = `${pct}%`; f.classList.toggle("low", pct < 25);
  $("#power-label").textContent = `${pct}%`;
  $("#power-detail").textContent = u.budget ? `$${u.cost_today.toFixed(2)} of $${u.budget.toFixed(2)} today` : `$${u.cost_today.toFixed(2)} today`;
}
async function renderMetrics(ms) {
  const box = $("#metrics-mini");
  if (!ms?.length) { box.innerHTML = `<p class="empty">Say “Edwin, track my weight at 182” to start a metric.</p>`; return; }
  box.innerHTML = "";
  for (const m of ms.slice(0, 6)) {
    const btn = h("button", { class: "metric", title: `Chart ${m.name}` }, h("span", { class: "metric-name" }, m.name),
      h("span", { class: "metric-val" }, fmtUnit(m.value, m.unit)));
    btn.onclick = () => showMetric(m.name);
    box.append(btn);
    api(`/api/metrics/${encodeURIComponent(m.name)}?days=30`).then((d) => { const s = spark(d.points.map((p) => p.value)); if (s) btn.append(s); }).catch(() => {});
  }
}
async function showMetric(name) {
  const d = await api(`/api/metrics/${encodeURIComponent(name)}?days=90`);
  const pts = d.points;
  showCard({ title: name, chart: { type: "line", unit: pts.at(-1)?.unit, labels: pts.map((p) => new Date(p.ts * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" })), series: [{ name, values: pts.map((p) => p.value) }] } });
  if (innerWidth <= 900) switchPane("center");
}
function renderJobs(jobs) {
  const ul = $("#jobs-mini");
  if (!jobs?.length) { ul.innerHTML = `<li class="empty">Nothing scheduled.</li>`; return; }
  ul.innerHTML = "";
  for (const j of jobs.slice(0, 6)) ul.append(h("li", {}, h("span", { class: "when" }, j.when), h("span", {}, j.title)));
}
const fmtUnit = (v, u) => ["$", "£", "€"].includes(u) ? `${u}${fmtNum(v)}` : `${fmtNum(v)}${u ? " " + u : ""}`;
const fmtNum = (v) => Math.abs(v) >= 1000 ? v.toLocaleString(undefined, { maximumFractionDigits: 0 }) : +(+v).toFixed(2);
const cap = (s) => (s || "").charAt(0).toUpperCase() + (s || "").slice(1);

// ── composer ─────────────────────────────────────────────────────
function submit() {
  const ta = $("#input");
  const text = ta.value.trim();
  if (!text && !S.attachments.length) return;
  player.unlock();
  const images = S.attachments.filter((a) => a.kind === "image").map((a) => ({ type: "image", source: { type: "base64", media_type: a.mime, data: a.data } }));
  const files = S.attachments.filter((a) => a.kind === "file").map((a) => a.path);
  let full = text || "Take a look at this.";
  if (files.length) full += `\n\n(Attached files saved in the workspace: ${files.join(", ")})`;
  send({ type: "chat", text: full, images: images.length ? images : undefined, deep: S.deep, focus: $("#focus").value || undefined, research: S.research || undefined });
  if (S.research) { S.research = false; $("#btn-research").setAttribute("aria-pressed", "false"); }
  ta.value = ""; autosize(); S.attachments = []; renderAttachments();
  if (innerWidth <= 900) switchPane("thread");
}
function autosize() { const ta = $("#input"); ta.style.height = "auto"; ta.style.height = Math.min(160, ta.scrollHeight) + "px"; }
async function addFiles(list) {
  for (const f of list) {
    if (f.type.startsWith("image/")) {
      const data = await new Promise((res) => { const r = new FileReader(); r.onload = () => res(String(r.result).split(",")[1]); r.readAsDataURL(f); });
      S.attachments.push({ kind: "image", name: f.name, mime: f.type, data });
    } else {
      const fd = new FormData(); fd.append("file", f);
      const r = await api("/api/upload", { method: "POST", body: fd });
      for (const p of r.saved || []) S.attachments.push({ kind: "file", name: f.name, path: p });
    }
  }
  renderAttachments();
}
function renderAttachments() {
  const box = $("#attachments"); box.innerHTML = "";
  S.attachments.forEach((a, i) => box.append(h("span", { title: "Remove", onclick: () => { S.attachments.splice(i, 1); renderAttachments(); } }, `${a.kind === "image" ? "🖼" : "📄"} ${a.name} ×`)));
}
async function grab(kind) {
  try {
    const stream = kind === "screen" ? await navigator.mediaDevices.getDisplayMedia({ video: true }) : await navigator.mediaDevices.getUserMedia({ video: true });
    const v = h("video", { muted: true, playsinline: true }); v.srcObject = stream; await v.play();
    await new Promise((r) => setTimeout(r, kind === "screen" ? 300 : 700));
    const c = document.createElement("canvas"); const scale = Math.min(1, 1600 / v.videoWidth);
    c.width = v.videoWidth * scale; c.height = v.videoHeight * scale;
    c.getContext("2d").drawImage(v, 0, 0, c.width, c.height);
    stream.getTracks().forEach((t) => t.stop());
    S.attachments.push({ kind: "image", name: kind === "screen" ? "screen.jpg" : "camera.jpg", mime: "image/jpeg", data: c.toDataURL("image/jpeg", 0.85).split(",")[1] });
    renderAttachments();
    $("#input").focus();
  } catch { toast("Capture cancelled"); }
}

// ── sessions ─────────────────────────────────────────────────────
const today = () => { const d = new Date(); return `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`; };
const freshId = () => "s-" + Date.now().toString(36);
const setting = (k, dflt) => { const v = S.state?.settings?.[k]; return v === undefined ? dflt : v; };

// A brand-new chat: on open/refresh, when Edwin restarts, and when the date changes at midnight.
function startFreshChat(reason) {
  S.session = freshId(); LS.set("session", S.session); LS.set("sessionDay", today());
  $("#pane-thread").classList.remove("temp");
  $("#btn-temp").setAttribute("aria-pressed", "false");
  if (reason === "midnight") toast("New day, new chat", "Yesterday's conversation is in the chat list.");
}

function watchMidnight() {
  setInterval(() => {
    if (!setting("new_chat_daily", true)) return;
    if (LS.get("sessionDay", today()) === today()) return;
    if (S.busy || S.speaking) return;            // wait until Edwin has finished the current answer
    startFreshChat("midnight");
    send({ type: "session", session: S.session });
    loadHistory();
  }, 20000);
}

function switchSession(id) {
  LS.set("sessionDay", today());
  S.session = id; LS.set("session", id);
  $("#pane-thread").classList.toggle("temp", id.startsWith("tmp-"));
  $("#btn-temp").setAttribute("aria-pressed", String(id.startsWith("tmp-")));
  send({ type: "session", session: id });
  loadHistory();
  $("#sessions-sheet").hidden = true;
}
async function openSessions() {
  const d = await api("/api/sessions");
  const ul = $("#sessions-list"); ul.innerHTML = "";
  for (const s of d.sessions.filter((s) => !s.id.startsWith("bg-"))) {
    const ag = s.meta?.agent && (S.state?.settings?.personas || []).find((p) => p.name === s.meta.agent);
    ul.append(h("li", {}, h("button", { onclick: () => switchSession(s.id), class: ag ? "agent-thread" : "", style: ag ? `--agent:${ag.color || "var(--arc)"}` : "" },
      h("span", {}, s.title || s.id), h("span", { class: "when" }, timeAgo(s.updated)))));
  }
  $("#sessions-sheet").hidden = false;
}

// ── phone location (for presence when the HUD is open on a phone) ─
function startLocationSharing() {
  const key = LS.get("deviceKey", ""), on = LS.get("shareLocation", false);
  if (!key || !on || !navigator.geolocation) return;
  let last = 0;
  navigator.geolocation.watchPosition((p) => {
    if (Date.now() - last < 60000) return;
    last = Date.now();
    send({ type: "location", device_key: key, lat: p.coords.latitude, lon: p.coords.longitude, accuracy: p.coords.accuracy });
  }, () => {}, { enableHighAccuracy: false, maximumAge: 60000 });
}

// ── misc UI ──────────────────────────────────────────────────────
function tickClock() {
  const d = new Date();
  const ck = getHud().clock;
  $("#clock-time").textContent = d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit", ...(ck === "12" ? { hour12: true } : ck === "24" ? { hourCycle: "h23" } : {}) });
  $("#clock-date").textContent = d.toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });
}
function switchPane(p) {
  $$(".pane").forEach((el) => el.classList.toggle("on", el.id === `pane-${p}`));
  $$("#mobile-tabs button").forEach((b) => b.classList.toggle("on", b.dataset.pane === p));
}

function wireUI() {
  $$("#mic-modes button").forEach((b) => b.onclick = () => setMicMode(b.dataset.mode));
  const micBtn = $("#mic");
  micBtn.addEventListener("pointerdown", (e) => {
    player.unlock();
    if (S.micMode === "off") { setMicMode("ptt").then(() => pttDown()); return; }
    if (S.micMode === "ptt") { e.preventDefault(); pttDown(); }
    else { player.stop(); send({ type: "stop" }); chime("tick"); }
  });
  ["pointerup", "pointerleave", "pointercancel"].forEach((ev) => micBtn.addEventListener(ev, pttUp));
  document.addEventListener("keydown", (e) => {
    const typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement?.tagName);
    if (e.code === "Space" && !typing && S.micMode === "ptt" && !e.repeat) { e.preventDefault(); pttDown(); }
    if (e.key === "Escape") {
      if (!$("#confirm").hidden) answerConfirm(false);
      else if (!$("#settings").hidden) $("#settings").hidden = true;
      else { player.stop(); send({ type: "stop" }); }
    }
  });
  document.addEventListener("keyup", (e) => { if (e.code === "Space" && S.micMode === "ptt") pttUp(); });
  $("#composer").onsubmit = (e) => { e.preventDefault(); submit(); };
  $("#input").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); } });
  $("#input").addEventListener("input", autosize);
  $("#input").addEventListener("paste", (e) => { const f = [...(e.clipboardData?.files || [])]; if (f.length) { e.preventDefault(); addFiles(f); } });
  $("#file-input").onchange = (e) => { addFiles([...e.target.files]); e.target.value = ""; };
  document.addEventListener("dragover", (e) => e.preventDefault());
  document.addEventListener("drop", (e) => { e.preventDefault(); if (e.dataTransfer?.files?.length) addFiles([...e.dataTransfer.files]); });
  const rs = $("#btn-research"); rs.setAttribute("aria-pressed", "false");
  rs.onclick = () => { S.research = !S.research; rs.setAttribute("aria-pressed", String(S.research)); if (S.research) toast("Research mode", "Your next message becomes a cited research report (takes a few minutes)."); };
  $("#btn-temp").onclick = () => switchSession(S.session.startsWith("tmp-") ? "main" : "tmp-" + Date.now().toString(36));
  $("#btn-temp").setAttribute("aria-pressed", String(S.session.startsWith("tmp-")));
  $("#pane-thread").classList.toggle("temp", S.session.startsWith("tmp-"));
  const deep = $("#btn-deep"); deep.setAttribute("aria-pressed", "false");
  deep.onclick = () => { S.deep = !S.deep; deep.setAttribute("aria-pressed", String(S.deep)); };
  const vo = $("#btn-voiceout"); vo.setAttribute("aria-pressed", String(S.voiceOut));
  vo.onclick = () => { S.voiceOut = !S.voiceOut; LS.set("voiceOut", S.voiceOut); vo.setAttribute("aria-pressed", String(S.voiceOut)); if (!S.voiceOut) player.stop(); send({ type: "hello", session: S.session, voice_out: S.voiceOut, speak_typed: S.voiceOut, profile: S.profile, computer: LS.get("computer", "") }); };
  $("#stop").onclick = () => { player.stop(); send({ type: "stop" }); };
  $("#confirm-yes").onclick = () => answerConfirm(true);
  $("#confirm-no").onclick = () => answerConfirm(false);
  $("#btn-settings").onclick = () => openSettings(ctx);
  document.addEventListener("edwin-open-settings", (ev) => openSettings(ctx, ev.detail));
  $("#settings-close").onclick = () => { $("#settings").hidden = true; refreshState(); };
  $("#btn-sessions").onclick = openSessions;
  $$("[data-close]").forEach((b) => b.onclick = () => b.closest(".sheet").hidden = true);
  $("#btn-standby").onclick = async () => {
    player.unlock();
    await api("/api/extras", { method: "POST", body: { standby: !S.standby } });
    if (!S.standby) toast("Standby", `Edwin is quiet until you say “${cap(S.state?.settings?.wake_word || "Edwin")}, wake up” — or press this button again.`);
  };
  $("#btn-new-session").onclick = () => switchSession("s-" + Date.now().toString(36));
  $("#browser-close").onclick = () => $("#browser-panel").hidden = true;
  $("#transcript-copy").onclick = () => navigator.clipboard?.writeText([...$$("#transcript p")].map((p) => p.textContent).join("\n")).then(() => toast("Copied"));
  $("#transcript-end").onclick = () => setMicMode("wake");
  $("#reactor").onclick = () => { player.unlock(); if (S.speaking || S.busy) { player.stop(); send({ type: "stop" }); } else if (S.micMode === "off") setMicMode("wake"); };
  $$("#mobile-tabs button").forEach((b) => b.onclick = () => switchPane(b.dataset.pane));

  // capture + quick actions
  const extra = h("div", { class: "row", style: "gap:4px" },
    h("button", { type: "button", class: "toggle", title: "Show Edwin your screen", onclick: () => grab("screen") }, "Screen"),
    h("button", { type: "button", class: "toggle", title: "Show Edwin your camera", onclick: () => grab("camera") }, "Camera"),
    h("button", { type: "button", class: "toggle live-btn", title: "Live vision: Edwin keeps watching your camera while you talk (Shift-click for your screen)", onclick: (e) => liveActive() ? stopLive() : startLive(e.shiftKey ? "screen" : "camera") }, "Live"));
  $("#composer").insertBefore(extra, $("#btn-deep"));
  const quick = h("div", { class: "row", id: "quick-actions", style: "flex-wrap:wrap;justify-content:center;margin-bottom:10px" });
  $("#caption").after(quick);
  renderQuick(DEFAULT_QUICK);
}

// Quick-action buttons under the reactor (editable in the HUD customizer)
export function renderQuick(list) {
  const box = $("#quick-actions");
  if (!box) return;
  box.innerHTML = "";
  for (const q of list || []) {
    if (!q?.label || !q?.say) continue;
    box.append(h("button", { class: "btn small", type: "button", title: q.say, onclick: () => { player.unlock(); send({ type: "chat", text: q.say }); } }, q.label));
  }
}

let lastMeta = {};
function renderPersonas(meta = lastMeta) {
  lastMeta = meta;
  const sel = $("#persona-select");
  sel.innerHTML = "";
  const act = activeMode()?.name || "";
  sel.append(h("option", { value: "" }, "Normal"), ...(S.state?.settings?.personas || []).map((p) => h("option", { value: p.name, selected: act === p.name }, p.agent ? `${p.agent} (${p.name})` : p.name)));
  sel.onchange = () => switchMode(sel.value);       // one active agent per person, same as the chips
  $("#btn-project").onclick = async () => {
    const cur = meta.instructions || "";
    const v = prompt("Standing instructions for this conversation (like a Project): goals, context, style.", cur);
    if (v == null) return;
    await api(`/api/sessions/${encodeURIComponent(S.session)}/meta`, { method: "POST", body: { instructions: v } });
    meta.instructions = v; toast("Instructions saved");
  };
}

document.addEventListener("edwin-mode", () => { if ($("#persona-select")) renderPersonas(); });

const ctx = { get state() { return S.state; }, profile: () => S.profile || "", switchSession: (id) => switchSession(id), renderQuick: (l) => renderQuick(l), reactor, refresh: refreshState, api, mic, player, LS, send, micMode: () => S.micMode, setProfile: (p) => { S.profile = p; LS.set("profile", p); reloadHud(); send({ type: "hello", session: S.session, voice_out: S.voiceOut, speak_typed: S.voiceOut, profile: p, computer: LS.get("computer", "") }); }, setComputer: (c) => { LS.set("computer", c); send({ type: "hello", session: S.session, voice_out: S.voiceOut, speak_typed: S.voiceOut, profile: S.profile, computer: c }); } };

boot();
