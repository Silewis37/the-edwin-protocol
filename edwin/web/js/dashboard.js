// Command-center panels: systems overview, system monitor, today's timeline, memory & activity, live feed,
// weather and network. Data comes from /api/dashboard (no model calls); refreshed every 30 s and on events.
import { $, h, api, timeAgo } from "./ui.js";
import { refreshMap } from "./map.js";

let last = null, timer = null, pending = null, seenFeed = 0, feedOpen = false;

export function startDashboard() {
  refresh();
  timer = setInterval(refresh, 30000);
  // tabs in the right pane
  for (const b of document.querySelectorAll(".thread-tabs [data-tab]")) {
    b.onclick = () => showTab(b.dataset.tab);
  }
}

// call after events that change what's shown (notifications, calls, jobs, presence…)
export function dashboardNudge() {
  clearTimeout(pending);
  pending = setTimeout(refresh, 1200);
}

function showTab(tab) {
  feedOpen = tab === "feed";
  for (const b of document.querySelectorAll(".thread-tabs [data-tab]")) {
    const on = b.dataset.tab === tab;
    b.classList.toggle("on", on); b.setAttribute("aria-selected", String(on));
  }
  $("#feed").hidden = !feedOpen;
  $("#messages").hidden = feedOpen;
  document.querySelector(".thread-head").hidden = feedOpen;
  if (feedOpen && last) { seenFeed = last.feed[0]?.ts || 0; badge(); }
}

async function refresh() {
  let d;
  try { d = await api("/api/dashboard"); } catch { return; }
  if (!d || !d.systems) return;
  last = d;
  refreshMap();
  status(d); systems(d); monitor(d.monitor); timeline(d.timeline); memory(d.memory, d.spend); feed(d.feed); chips(d);
}

function status(d) {
  const el = $("#sys-status"), v = $("#sys-status-v");
  v.textContent = d.status;
  el.classList.toggle("attention", d.status !== "OPTIMAL");
  el.title = d.attention?.length ? `Needs attention: ${d.attention.join(", ")}` : "All systems nominal";
  $("#sys-version").textContent = `v${d.version}`;
}

const ICONS = {
  ai: '<circle cx="12" cy="12" r="3"/><circle cx="12" cy="12" r="8"/><path d="M12 1v3M12 20v3M1 12h3M20 12h3"/>',
  voice: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  memory: '<ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
  local: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>',
  phone: '<path d="M5 3h4l2 5-2.5 1.5a11 11 0 0 0 6 6L16 13l5 2v4a2 2 0 0 1-2 2A16 16 0 0 1 3 5a2 2 0 0 1 2-2z"/>',
  integrations: '<path d="M9 3v6M15 3v6M7 9h10v3a5 5 0 0 1-10 0zM12 17v4"/>',
  computers: '<rect x="2" y="4" width="13" height="10" rx="1.5"/><rect x="17" y="7" width="5" height="12" rx="1"/><path d="M6 18h5"/>',
  remote: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  standby: '<path d="M12 3v8"/><path d="M6.3 6.3a8 8 0 1 0 11.4 0"/>',
};

function systems(d) {
  const ul = $("#systems-list");
  ul.innerHTML = "";
  for (const s of d.systems) {
    const tab = { ai: "local", local: "local", voice: "voice", phone: "integrations", integrations: "integrations", remote: "general", computers: "computers" }[s.id];
    ul.append(h("li", { class: `sys ${s.level}${tab ? " clickable" : ""}`, title: tab ? "Open details" : "",
      onclick: tab ? () => document.dispatchEvent(new CustomEvent("edwin-open-settings", { detail: tab })) : null },
      h("span", { class: "sys-ico", html: `<svg viewBox="0 0 24 24">${ICONS[s.id] || ICONS.ai}</svg>` }),
      h("span", { class: "sys-name" }, s.name), h("span", { class: "sys-dot", title: s.level }),
      h("span", { class: "sys-detail" }, s.detail)));
  }
}

function ring(label, pct, sub) {
  const r = 26, c = 2 * Math.PI * r, p = Math.max(0, Math.min(100, pct || 0));
  const lvl = p >= 90 ? "hot" : p >= 75 ? "warm" : "";
  return h("div", { class: `ring ${lvl}`, title: sub || "" , html:
    `<svg viewBox="0 0 64 64" aria-hidden="true"><circle class="trk" cx="32" cy="32" r="${r}"/>` +
    `<circle class="val" cx="32" cy="32" r="${r}" stroke-dasharray="${(p / 100) * c} ${c}"/></svg>` +
    `<div class="ring-txt"><b>${p}%</b><span>${label}</span></div>` });
}

function monitor(m) {
  const box = $("#rings");
  box.innerHTML = "";
  box.append(ring("CPU", m.cpu), ring("RAM", m.ram), ring("Disk", m.disk, `${m.disk_free_gb} GB free`));
  const up = m.uptime_min >= 1440 ? `${Math.floor(m.uptime_min / 1440)}d ${Math.floor((m.uptime_min % 1440) / 60)}h`
    : m.uptime_min >= 60 ? `${Math.floor(m.uptime_min / 60)}h ${m.uptime_min % 60}m` : `${m.uptime_min}m`;
  $("#mon-uptime").textContent = `up ${up}`;
}

function timeline(items) {
  const ol = $("#timeline");
  ol.innerHTML = "";
  $("#tl-count").textContent = items.length ? `${items.length}` : "";
  if (!items.length) { ol.append(h("li", { class: "empty" }, "Nothing else on today.")); return; }
  for (const it of items) {
    ol.append(h("li", { class: `tl ${it.when === "done" ? "done" : it.when === "now" ? "now" : ""}` },
      h("span", { class: "tl-time" }, it.time),
      h("span", { class: "tl-dot" }),
      h("span", { class: "tl-title" }, it.title, it.account ? h("span", { class: "tl-acct" }, ` · ${it.account}`) : null),
      h("span", { class: "tl-when" }, it.when === "done" ? "Done" : it.when === "now" ? "Now" : it.when)));
  }
}

function memory(m, spend) {
  const box = $("#mem-stats");
  box.innerHTML = "";
  const stat = (n, l) => h("div", { class: "stat" }, h("b", {}, (n ?? 0).toLocaleString()), h("span", {}, l));
  box.append(stat(m.memories, "memories"), stat(m.turns_today, "requests today"), stat(m.tools_today, "tool calls today"),
    stat(m.conversations, "conversations"),
    h("div", { class: "stat" }, h("b", {}, `$${(spend?.cost_today || 0).toFixed(2)}`), h("span", {}, "spent today")),
    stat(m.people, m.people === 1 ? "person" : "people"));
}

const TAGS = { place: "PLACE", info: "INFO", call: "CALL", protocol: "PROTOCOL", presence: "PRESENCE", vpn: "VPN", app: "APP", alert: "ALERT" };
function feed(items) {
  const box = $("#feed");
  box.innerHTML = "";
  if (!items.length) box.append(h("p", { class: "empty" }, "Nothing yet. Notifications, calls, protocols, presence changes and alerts appear here."));
  for (const it of items) {
    box.append(h("div", { class: `feed-item ${it.level}` },
      h("div", { class: "feed-top" }, h("span", { class: "feed-title" }, it.title),
        h("span", { class: `feed-tag ${it.level === "warn" ? "warn" : ""}` }, it.level === "warn" ? "WARN" : (TAGS[it.tag] || it.tag.toUpperCase()))),
      it.body ? h("div", { class: "feed-body" }, it.body) : null,
      h("div", { class: "feed-when" }, timeAgo(it.ts))));
  }
  if (feedOpen) seenFeed = items[0]?.ts || 0;
  badge();
}

function badge() {
  const b = $("#feed-badge");
  if (!last) return;
  const n = last.feed.filter((x) => x.ts > seenFeed).length;
  if (!seenFeed) { seenFeed = last.feed[0]?.ts || 0; b.hidden = true; return; }   // first load: nothing "new"
  b.hidden = !n || feedOpen; b.textContent = n > 9 ? "9+" : String(n);
}

function chips(d) {
  const w = d.weather, n = d.network;
  const cw = $("#chip-weather"), cn = $("#chip-net");
  if (w && !w.error) { cw.hidden = false; cw.textContent = `${w.icon} ${w.temp} ${w.text} · ${w.place}`; cw.title = `Today ${w.hi} / ${w.lo}`; }
  else { cw.hidden = true; }
  if (n) {
    cn.hidden = false;
    cn.textContent = n.online ? `● Network ${n.label}` : "● Offline";
    cn.classList.toggle("bad", !n.online);
    cn.title = n.ms != null ? `${n.ms} ms to Claude's servers` : "No internet connection";
  }
}
