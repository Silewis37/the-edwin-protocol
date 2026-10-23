// DOM helpers, toasts, sparklines and charts.
import { esc } from "./md.js";

export const $ = (s, el = document) => el.querySelector(s);
export const $$ = (s, el = document) => [...el.querySelectorAll(s)];

export function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "html") el.innerHTML = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  return el;
}

export async function api(path, opts = {}) {
  const res = await fetch(path, {
    credentials: "same-origin",
    headers: opts.body && !(opts.body instanceof FormData) ? { "Content-Type": "application/json" } : {},
    ...opts,
    body: opts.body && !(opts.body instanceof FormData) && typeof opts.body !== "string" ? JSON.stringify(opts.body) : opts.body,
  });
  if (res.status === 401) throw Object.assign(new Error("unauthorized"), { status: 401 });
  const ct = res.headers.get("content-type") || "";
  return ct.includes("json") ? res.json() : res;
}

export function toast(title, body = "", level = "normal", ms = 6500) {
  const t = h("div", { class: `toast ${level}`, role: "status" }, h("b", {}, title), body ? h("p", {}, body) : null);
  $("#toasts").append(t);
  setTimeout(() => t.remove(), ms);
  t.addEventListener("click", () => t.remove());
}

export function timeAgo(ts) {
  const s = (Date.now() / 1000 - ts) | 0;
  if (s < 60) return "just now";
  if (s < 3600) return `${(s / 60) | 0} min ago`;
  if (s < 86400) return `${(s / 3600) | 0} h ago`;
  return new Date(ts * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export function spark(values, w = 200, hgt = 22) {
  if (!values || values.length < 2) return null;
  const min = Math.min(...values), max = Math.max(...values), r = max - min || 1;
  const pts = values.map((v, i) => `${((i / (values.length - 1)) * w).toFixed(1)},${(hgt - 2 - ((v - min) / r) * (hgt - 4)).toFixed(1)}`);
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", `0 0 ${w} ${hgt}`);
  svg.setAttribute("preserveAspectRatio", "none");
  svg.classList.add("spark");
  svg.innerHTML = `<polyline points="${pts.join(" ")}" fill="none" vector-effect="non-scaling-stroke"/>`;
  return svg;
}

// Line or bar chart: {type, labels, series:[{name, values}], unit}
export function chart(spec) {
  const W = 720, H = 220, P = { l: 48, r: 12, t: 12, b: 26 };
  const series = spec.series || [];
  const all = series.flatMap((s) => s.values).filter((v) => v != null && isFinite(v));
  if (!all.length) return h("p", { class: "empty" }, "No data to chart.");
  let min = Math.min(...all), max = Math.max(...all);
  if (spec.type === "bar") min = Math.min(0, min);
  if (min === max) { min -= 1; max += 1; }
  const pad = (max - min) * 0.08; min -= spec.type === "bar" ? 0 : pad; max += pad;
  const n = Math.max(...series.map((s) => s.values.length));
  const x = (i) => P.l + (n === 1 ? (W - P.l - P.r) / 2 : (i / (n - 1)) * (W - P.l - P.r));
  const y = (v) => P.t + (1 - (v - min) / (max - min)) * (H - P.t - P.b);
  const fmt = (v) => Math.abs(v) >= 1000 ? v.toLocaleString(undefined, { maximumFractionDigits: 0 }) : +v.toFixed(2);
  let g = `<defs><linearGradient id="chart-grad" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="#8FE3FF" stop-opacity=".28"/><stop offset="1" stop-color="#8FE3FF" stop-opacity="0"/></linearGradient></defs>`;
  for (let k = 0; k <= 4; k++) {
    const v = min + ((max - min) * k) / 4;
    g += `<line class="axis" x1="${P.l}" x2="${W - P.r}" y1="${y(v)}" y2="${y(v)}"/><text x="${P.l - 6}" y="${y(v) + 4}" text-anchor="end">${esc(String(fmt(v)))}</text>`;
  }
  const labels = spec.labels || [];
  const step = Math.max(1, Math.ceil(labels.length / 7));
  labels.forEach((lb, i) => { if (i % step === 0) g += `<text x="${x(i)}" y="${H - 6}" text-anchor="middle">${esc(String(lb))}</text>`; });
  series.forEach((s, si) => {
    if (spec.type === "bar") {
      const bw = Math.max(2, ((W - P.l - P.r) / n) * 0.7 / series.length);
      s.values.forEach((v, i) => { g += `<rect class="bar-${si}" x="${x(i) - (bw * series.length) / 2 + si * bw}" y="${y(Math.max(v, 0))}" width="${bw}" height="${Math.abs(y(v) - y(0))}" rx="2"><title>${esc(labels[i] || "")}: ${fmt(v)}</title></rect>`; });
    } else {
      const pts = s.values.map((v, i) => (v == null ? null : [x(i), y(v)])).filter(Boolean);
      const d = pts.map((p, i) => `${i ? "L" : "M"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join("");
      if (si === 0 && pts.length > 1) g += `<path class="area" d="${d}L${pts.at(-1)[0]},${H - P.b}L${pts[0][0]},${H - P.b}Z"/>`;
      g += `<path class="series-${si}" d="${d}" fill="none" stroke-width="2"/>`;
      const last = pts.at(-1);
      if (last) g += `<circle cx="${last[0]}" cy="${last[1]}" r="3.5" fill="#E8FBFF"/>`;
    }
  });
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.classList.add("chart");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", `${series.map((s) => s.name).join(", ")} chart`);
  svg.innerHTML = g;
  return svg;
}

export function copyText(text) {
  navigator.clipboard?.writeText(text).then(() => toast("Copied"), () => toast("Couldn't copy", "Select and copy it manually."));
}
