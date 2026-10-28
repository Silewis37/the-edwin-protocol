// Live location map (OwnTracks / Shortcuts / MacroDroid → Edwin). Leaflet + OpenStreetMap, loaded only when a phone
// has actually sent a location, so the HUD stays light for people who don't use tracking.
import { $, h, api, timeAgo } from "./ui.js";

let L = null, map = null, layer = null, loading = null, selected = "", fitted = false, lastData = null;

function loadLeaflet() {
  if (L) return Promise.resolve(L);
  if (loading) return loading;
  loading = new Promise((ok, fail) => {
    const css = document.createElement("link");
    css.rel = "stylesheet"; css.href = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.css";
    document.head.append(css);
    const s = document.createElement("script");
    s.src = "https://unpkg.com/leaflet@1.9.4/dist/leaflet.js";
    s.onload = () => { L = window.L; ok(L); };
    s.onerror = () => { loading = null; fail(new Error("map library unavailable")); };
    document.head.append(s);
  });
  return loading;
}

const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

function where(d) {
  return d.place || [d.street, d.city].filter(Boolean).join(", ") || `${d.lat.toFixed(4)}, ${d.lon.toFixed(4)}`;
}

export async function refreshMap() {
  const tile = $("#tile-map");
  if (!tile) return;
  let d;
  const qs = selected ? `?device=${encodeURIComponent(selected)}&hours=24` : "";
  try { d = await api(`/api/locations${qs}`); } catch { return; }
  if (!d?.devices?.length) { tile.hidden = true; return; }
  if (!selected) { selected = [...d.devices].sort((a, b) => (b.ts || 0) - (a.ts || 0))[0].name; return refreshMap(); }
  tile.hidden = false;
  lastData = d;
  people(d);
  try { await loadLeaflet(); } catch { $("#map").textContent = "Map unavailable offline."; return; }
  draw(d);
}

function people(d) {
  const box = $("#map-people");
  box.innerHTML = "";
  for (const x of d.devices) {
    const batt = x.batt != null ? ` · ${Math.round(x.batt)}%${x.charging ? "⚡" : ""}` : "";
    box.append(h("button", { class: `map-dev ${x.name === selected ? "on" : ""}`, type: "button",
      onclick: () => { selected = x.name; fitted = false; refreshMap(); } },
      h("b", {}, x.owner || x.name), h("span", {}, where(x)),
      h("span", { class: "map-when" }, `${x.ts ? timeAgo(x.ts) : ""}${batt}`)));
  }
}

function draw(d) {
  if (!map) {
    map = L.map("map", { zoomControl: false, attributionControl: true, worldCopyJump: true });
    // CARTO's free dark basemap (OpenStreetMap data). OSM's own tile servers block apps like this one.
    L.tileLayer("https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
      { maxZoom: 20, subdomains: "abcd", referrerPolicy: "strict-origin-when-cross-origin",
        attribution: '© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> © <a href="https://carto.com/attributions" target="_blank" rel="noopener">CARTO</a>' }).addTo(map);
    L.control.zoom({ position: "topright" }).addTo(map);
    layer = L.layerGroup().addTo(map);
    new ResizeObserver(() => map.invalidateSize()).observe($("#map"));
  }
  layer.clearLayers();
  for (const p of d.places) {
    L.circle([p.lat, p.lon], { radius: p.radius, color: "#8fe3ff", weight: 1, fillOpacity: 0.08 })
      .bindTooltip(esc(p.name)).addTo(layer);
  }
  if (d.track.length > 1) {
    L.polyline(d.track.map((t) => [t[0], t[1]]), { color: "#8fe3ff", weight: 2, opacity: 0.7, dashArray: "4 4" }).addTo(layer);
  }
  const pts = [];
  for (const x of d.devices) {
    const me = x.name === selected;
    const icon = L.divIcon({ className: "", iconSize: [18, 18], iconAnchor: [9, 9],
      html: `<div class="map-pin ${me ? "on" : ""}"><span>${esc((x.owner || x.name)[0] || "?")}</span></div>` });
    L.marker([x.lat, x.lon], { icon }).bindPopup(
      `<b>${esc(x.owner || x.name)}</b><br>${esc(where(x))}${x.city && x.place ? `<br>${esc(x.city)}` : ""}` +
      `<br><small>${x.ts ? esc(timeAgo(x.ts)) : ""}${x.batt != null ? ` · battery ${Math.round(x.batt)}%` : ""}</small>`).addTo(layer);
    if (x.acc && x.acc > 30) L.circle([x.lat, x.lon], { radius: x.acc, color: "#8fe3ff", weight: 0, fillOpacity: 0.1 }).addTo(layer);
    if (me) pts.push([x.lat, x.lon]);
  }
  map.invalidateSize();
  if (!fitted) {
    fitted = true;
    const tr = d.track.map((t) => [t[0], t[1]]).concat(pts);
    if (tr.length > 1) map.fitBounds(tr, { padding: [24, 24], maxZoom: 15 }); else map.setView(pts[0], 14);
  }
}

export function mapResize() { if (map) setTimeout(() => map.invalidateSize(), 80); }
