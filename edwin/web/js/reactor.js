// The arc reactor: Edwin's face. Reacts to your voice (listening), thought (gold), and his own speech.
const G = { ice: [143, 227, 255], arc: [232, 251, 255], style: "rings", glow: 1 };
const GOLD = [255, 181, 71], HAZE = [94, 125, 143], RED = [255, 90, 78];
// HUD customizer: accent / core colours ([r,g,b]), style rings | minimal | orb, glow 0..1.5 — for the main reactor.
// A reactor can also carry its own theme (the agents shown beside the main one).
export function setReactorTheme({ ice, arc, style, glow } = {}) {
  if (ice) G.ice = ice;
  if (arc) G.arc = arc;
  if (style) G.style = style;
  if (glow != null && Number.isFinite(+glow)) G.glow = +glow;
}
const rgba = (c, a) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;

// Reactor designs besides the classic arc reactor ("rings") — each has its own silhouette so agents are told apart
// at a glance: hex (Forge), gauge (Ledger), atom (Atlas), orb (Hearth), pulse (Sage), star (Spark), radar (Vector).
export const DESIGNS = [["rings", "Arc reactor"], ["minimal", "Minimal ring"], ["orb", "Orb"], ["hex", "Hex core"],
  ["radar", "Radar"], ["atom", "Atom"], ["gauge", "Gauge"], ["pulse", "Pulse waves"], ["star", "Star"]];
const poly = (g, cx, cy, r, n, rot) => {
  g.beginPath();
  for (let k = 0; k <= n; k++) { const a = rot + (k * Math.PI * 2) / n; k ? g.lineTo(cx + Math.cos(a) * r, cy + Math.sin(a) * r) : g.moveTo(cx + Math.cos(a) * r, cy + Math.sin(a) * r); }
};
const FRAMES = {
  hex(g, { cx, cy, R, base, alive, t, d }) {
    g.lineWidth = 2.5 * d; g.strokeStyle = rgba(base, alive ? 0.6 : 0.25);
    poly(g, cx, cy, R * 0.93, 6, -Math.PI / 2 + t * 0.06); g.stroke();
    g.lineWidth = 1 * d; g.strokeStyle = rgba(base, alive ? 0.25 : 0.1);
    poly(g, cx, cy, R * 0.86, 6, -Math.PI / 2 + t * 0.06); g.stroke();
    for (let k = 0; k < 6; k++) {                    // rotating hex segments
      const a0 = -Math.PI / 2 - t * 0.35 + (k * Math.PI) / 3, a1 = a0 + Math.PI / 3 * 0.55;
      g.strokeStyle = rgba(base, (alive ? 0.55 : 0.2) * (k % 2 ? 0.5 : 1)); g.lineWidth = 5 * d;
      g.beginPath(); g.moveTo(cx + Math.cos(a0) * R * 0.72, cy + Math.sin(a0) * R * 0.72);
      g.lineTo(cx + Math.cos(a1) * R * 0.72, cy + Math.sin(a1) * R * 0.72); g.stroke();
    }
  },
  radar(g, { cx, cy, R, base, alive, t, d }) {
    g.lineWidth = 1 * d;
    for (const r of [0.92, 0.72, 0.52]) { g.strokeStyle = rgba(base, alive ? 0.35 : 0.15); g.beginPath(); g.arc(cx, cy, R * r, 0, Math.PI * 2); g.stroke(); }
    g.strokeStyle = rgba(base, alive ? 0.2 : 0.08);
    g.beginPath(); g.moveTo(cx - R * 0.92, cy); g.lineTo(cx + R * 0.92, cy); g.moveTo(cx, cy - R * 0.92); g.lineTo(cx, cy + R * 0.92); g.stroke();
    if (!alive) return;
    const a = t * 1.1;
    for (let k = 0; k < 30; k++) {                   // sweep with a fading tail
      g.strokeStyle = rgba(base, 0.5 * (1 - k / 30)); g.lineWidth = 3 * d;
      const b = a - k * 0.025;
      g.beginPath(); g.moveTo(cx, cy); g.lineTo(cx + Math.cos(b) * R * 0.92, cy + Math.sin(b) * R * 0.92); g.stroke();
    }
    for (const [ba, br] of [[0.7, 0.62], [2.4, 0.8], [4.1, 0.45], [5.3, 0.7]]) {
      const age = ((a - ba) % (Math.PI * 2) + Math.PI * 2) % (Math.PI * 2);
      g.fillStyle = rgba(base, Math.max(0, 1 - age / 3));
      g.beginPath(); g.arc(cx + Math.cos(ba) * R * br, cy + Math.sin(ba) * R * br, 3.5 * d, 0, Math.PI * 2); g.fill();
    }
  },
  atom(g, { cx, cy, R, base, ARC, alive, t, d }) {
    for (let k = 0; k < 3; k++) {
      const rot = (k * Math.PI) / 3 + t * 0.08;
      g.save(); g.translate(cx, cy); g.rotate(rot);
      g.strokeStyle = rgba(base, alive ? 0.45 : 0.18); g.lineWidth = 1.8 * d;
      g.beginPath(); g.ellipse(0, 0, R * 0.9, R * 0.33, 0, 0, Math.PI * 2); g.stroke();
      if (alive) {
        const e = t * (1.4 + k * 0.3) + k * 2;
        g.fillStyle = rgba(ARC, 0.95);
        g.beginPath(); g.arc(Math.cos(e) * R * 0.9, Math.sin(e) * R * 0.33, 4.5 * d, 0, Math.PI * 2); g.fill();
      }
      g.restore();
    }
  },
  gauge(g, { cx, cy, R, base, ARC, lv, alive, t, d }) {
    const a0 = Math.PI * 0.75, span = Math.PI * 1.5;
    g.lineWidth = 6 * d; g.strokeStyle = rgba(base, alive ? 0.22 : 0.1);
    g.beginPath(); g.arc(cx, cy, R * 0.86, a0, a0 + span); g.stroke();
    const v = alive ? Math.min(1, 0.35 + lv * 0.6 + Math.sin(t * 0.6) * 0.08) : 0.05;
    g.strokeStyle = rgba(base, alive ? 0.7 : 0.2);
    g.beginPath(); g.arc(cx, cy, R * 0.86, a0, a0 + span * v); g.stroke();
    for (let i = 0; i <= 30; i++) {
      const a = a0 + (span * i) / 30, major = i % 5 === 0;
      g.strokeStyle = rgba(base, major ? 0.6 : 0.25); g.lineWidth = (major ? 2 : 1) * d;
      g.beginPath(); g.moveTo(cx + Math.cos(a) * R * (major ? 0.68 : 0.72), cy + Math.sin(a) * R * (major ? 0.68 : 0.72));
      g.lineTo(cx + Math.cos(a) * R * 0.76, cy + Math.sin(a) * R * 0.76); g.stroke();
    }
    const na = a0 + span * v;                          // needle
    g.strokeStyle = rgba(ARC, alive ? 0.9 : 0.3); g.lineWidth = 2.5 * d;
    g.beginPath(); g.moveTo(cx + Math.cos(na) * R * 0.36, cy + Math.sin(na) * R * 0.36);
    g.lineTo(cx + Math.cos(na) * R * 0.8, cy + Math.sin(na) * R * 0.8); g.stroke();
  },
  pulse(g, { cx, cy, R, base, alive, t, d }) {
    for (let k = 0; k < 4; k++) {
      const p = alive ? ((t * 0.35 + k / 4) % 1) : 0.25 + k * 0.2;
      g.strokeStyle = rgba(base, (alive ? 0.55 : 0.18) * (1 - p)); g.lineWidth = (3 - p * 2) * d;
      g.beginPath(); g.arc(cx, cy, R * (0.4 + p * 0.55), 0, Math.PI * 2); g.stroke();
    }
    g.strokeStyle = rgba(base, alive ? 0.4 : 0.15); g.lineWidth = 1 * d;
    g.beginPath(); g.arc(cx, cy, R * 0.95, 0, Math.PI * 2); g.stroke();
  },
  star(g, { cx, cy, R, base, alive, t, d }) {
    for (const [r, n, sp, al] of [[0.92, 8, 0.12, 0.5], [0.78, 12, -0.2, 0.28]]) {
      g.strokeStyle = rgba(base, alive ? al : al * 0.4); g.lineWidth = 1.6 * d;
      g.beginPath();
      for (let k = 0; k <= n * 2; k++) {
        const a = -Math.PI / 2 + t * sp + (k * Math.PI) / n, rr = R * (k % 2 ? r * 0.72 : r);
        k ? g.lineTo(cx + Math.cos(a) * rr, cy + Math.sin(a) * rr) : g.moveTo(cx + Math.cos(a) * rr, cy + Math.sin(a) * rr);
      }
      g.closePath(); g.stroke();
    }
  },
};

export class Reactor {
  constructor(canvas, theme = null) {
    this.theme = theme;      // null = follow the HUD theme
    this.c = canvas;
    this.g = canvas.getContext("2d");
    this.state = "offline";
    this.level = 0;          // 0..1 mic or speech energy (smoothed)
    this.target = 0;
    this.spectrum = null;    // Uint8Array from the player while speaking
    this.t = 0;
    this.reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    this.resize();
    new ResizeObserver(() => this.resize()).observe(canvas);
    this.loop = this.loop.bind(this);
    requestAnimationFrame(this.loop);
  }
  resize() {
    const r = this.c.getBoundingClientRect(), d = Math.min(devicePixelRatio || 1, 2);
    this.c.width = Math.max(1, r.width * d); this.c.height = Math.max(1, r.height * d);
    this.d = d;
  }
  setState(s) { this.state = s; }
  setLevel(v) { this.target = Number.isFinite(v) ? Math.max(0, Math.min(1, v)) : 0; }

  loop(ts) {
    requestAnimationFrame(this.loop);
    const dt = Math.min(0.05, (ts - (this.last || ts)) / 1000);
    this.last = ts;
    if (!this.reduced) this.t += dt;
    this.level += (this.target - this.level) * (this.target > this.level ? 0.45 : 0.12);
    if (!Number.isFinite(this.level)) this.level = 0;
    if (!Number.isFinite(this.t)) this.t = 0;
    try { this.draw(); } catch (e) { this.level = this.target = 0; }  // one bad frame must never freeze the reactor
  }

  draw() {
    const T = this.theme || {};
    const ICE = T.ice || G.ice, ARC = T.arc || G.arc, STYLE = T.style || G.style, GLOW = T.glow ?? G.glow;
    this._t = { ARC, GLOW };
    const g = this.g, W = this.c.width, H = this.c.height, cx = W / 2, cy = H / 2, R = Math.min(W, H) / 2 * 0.92;
    g.clearRect(0, 0, W, H);
    const st = this.state;
    const base = st === "thinking" ? GOLD : st === "offline" ? HAZE : st === "error" ? RED : ICE;
    const lv = this.level, t = this.t;
    const alive = st !== "offline";

    // soft glow
    const glow = g.createRadialGradient(cx, cy, R * 0.05, cx, cy, R * 0.75);
    glow.addColorStop(0, rgba(base, Math.min(1, (alive ? 0.22 + lv * 0.25 : 0.06) * GLOW)));
    glow.addColorStop(1, rgba(base, 0));
    g.fillStyle = glow; g.beginPath(); g.arc(cx, cy, R, 0, Math.PI * 2); g.fill();

    g.lineCap = "round";
    if (STYLE === "orb") return this.drawOrb(g, cx, cy, R, base, lv, t, st, alive);
    const classic = STYLE === "rings" || STYLE === "minimal" || !FRAMES[STYLE];
    const spin = st === "thinking" ? 3.2 : st === "listening" ? 1.6 : st === "speaking" ? 1.3 : 1;
    if (!classic) FRAMES[STYLE](g, { cx, cy, R, base, ARC, lv, t: t * spin, st, alive, d: this.d });
    // outer tick ring
    const ticks = !classic || STYLE === "minimal" ? 0 : 120;
    for (let i = 0; i < ticks; i++) {
      const a = (i / ticks) * Math.PI * 2 + t * 0.05;
      const major = i % 10 === 0;
      const r1 = R * (major ? 0.9 : 0.93), r2 = R * 0.97;
      g.strokeStyle = rgba(base, major ? 0.55 : 0.18);
      g.lineWidth = (major ? 2 : 1) * this.d;
      g.beginPath(); g.moveTo(cx + Math.cos(a) * r1, cy + Math.sin(a) * r1); g.lineTo(cx + Math.cos(a) * r2, cy + Math.sin(a) * r2); g.stroke();
    }

    // segmented rotating arcs
    const arcs = !classic ? [] : STYLE === "minimal" ? [{ r: 0.8, segs: 1, w: 1.5, speed: 0.1, len: 0.96, a: 0.4 }] : [
      { r: 0.8, segs: 3, w: 3, speed: 0.25, len: 0.55, a: 0.55 },
      { r: 0.72, segs: 8, w: 1.5, speed: -0.4, len: 0.6, a: 0.35 },
      { r: 0.64, segs: 2, w: 6, speed: 0.15, len: 0.25, a: 0.25 },
    ];
    for (const ar of arcs) {
      const step = (Math.PI * 2) / ar.segs;
      g.strokeStyle = rgba(base, ar.a * (alive ? 1 : 0.5));
      g.lineWidth = ar.w * this.d;
      for (let k = 0; k < ar.segs; k++) {
        const a0 = k * step + t * ar.speed * spin;
        g.beginPath(); g.arc(cx, cy, R * ar.r, a0, a0 + step * ar.len); g.stroke();
      }
    }

    // thinking comet
    if (st === "thinking") {
      for (let k = 0; k < 24; k++) {
        const a = t * 4 - k * 0.07;
        g.fillStyle = rgba(GOLD, 0.9 * (1 - k / 24));
        g.beginPath(); g.arc(cx + Math.cos(a) * R * 0.86, cy + Math.sin(a) * R * 0.86, (3.2 - k * 0.11) * this.d, 0, Math.PI * 2); g.fill();
      }
    }

    // radial bars: spectrum when speaking, energy when listening
    const bars = 72, inner = R * 0.42;
    for (let i = 0; i < bars; i++) {
      let v;
      if (st === "speaking" && this.spectrum) {
        const idx = Math.floor(((i < bars / 2 ? i : bars - i) / (bars / 2)) * this.spectrum.length * 0.45);
        v = this.spectrum[idx] / 255;
      } else {
        v = lv * (0.55 + 0.45 * Math.sin(i * 0.9 + t * 7)) + (alive ? 0.04 + 0.03 * Math.sin(i * 0.5 + t * 1.5) : 0.02);
      }
      const len = R * (0.03 + v * 0.16);
      const a = (i / bars) * Math.PI * 2 - Math.PI / 2;
      g.strokeStyle = rgba(st === "speaking" ? ARC : base, 0.35 + v * 0.6);
      g.lineWidth = 2 * this.d;
      g.beginPath(); g.moveTo(cx + Math.cos(a) * inner, cy + Math.sin(a) * inner);
      g.lineTo(cx + Math.cos(a) * (inner + len), cy + Math.sin(a) * (inner + len)); g.stroke();
    }

    // core
    const pulse = alive ? 1 + lv * 0.25 + (st === "idle" ? Math.sin(t * 1.4) * 0.02 : 0) : 1;
    const core = g.createRadialGradient(cx, cy, 0, cx, cy, R * 0.34 * pulse);
    core.addColorStop(0, rgba(ARC, alive ? 0.95 : 0.25));
    core.addColorStop(0.35, rgba(base, alive ? 0.55 : 0.15));
    core.addColorStop(1, rgba(base, 0));
    g.fillStyle = core; g.beginPath(); g.arc(cx, cy, R * 0.34 * pulse, 0, Math.PI * 2); g.fill();
    g.strokeStyle = rgba(ARC, alive ? 0.8 : 0.25); g.lineWidth = 1.5 * this.d;
    g.beginPath(); g.arc(cx, cy, R * 0.2, 0, Math.PI * 2); g.stroke();
    // centre emblem: the Mk VI triangle for the classic reactor, a different shape for each other design
    g.strokeStyle = rgba(ARC, alive ? 0.35 : 0.12); g.lineWidth = 1 * this.d;
    const glyph = { hex: [6, 0.27], radar: [4, 0.24], atom: [0, 0], gauge: [4, 0.22], pulse: [0, 0], star: [5, 0.3] }[STYLE];
    if (!glyph || glyph[0]) {
      const n = glyph ? glyph[0] : 3, rr = R * (glyph ? glyph[1] : 0.3);
      g.beginPath();
      for (let k = 0; k < n * (STYLE === "star" ? 2 : 1); k++) {
        const a = -Math.PI / 2 + (k * Math.PI * 2) / (n * (STYLE === "star" ? 2 : 1)) + t * 0.05;
        const r2 = STYLE === "star" && k % 2 ? rr * 0.45 : rr;
        const px = cx + Math.cos(a) * r2, py = cy + Math.sin(a) * r2;
        k ? g.lineTo(px, py) : g.moveTo(px, py);
      }
      g.closePath(); g.stroke();
    }
  }

  // "Orb": a soft breathing sphere, no rings
  drawOrb(g, cx, cy, R, base, lv, t, st, alive) {
    const { ARC, GLOW } = this._t;
    const pulse = alive ? 1 + lv * 0.35 + Math.sin(t * (st === "thinking" ? 5 : 1.3)) * 0.03 : 1;
    const r = R * 0.55 * pulse;
    const halo = g.createRadialGradient(cx, cy, r * 0.6, cx, cy, R);
    halo.addColorStop(0, rgba(base, Math.min(1, 0.25 * GLOW)));
    halo.addColorStop(1, rgba(base, 0));
    g.fillStyle = halo; g.beginPath(); g.arc(cx, cy, R, 0, Math.PI * 2); g.fill();
    const body = g.createRadialGradient(cx - r * 0.3, cy - r * 0.35, r * 0.05, cx, cy, r);
    body.addColorStop(0, rgba(st === "speaking" ? ARC : ARC, alive ? 0.95 : 0.3));
    body.addColorStop(0.45, rgba(base, alive ? 0.7 : 0.2));
    body.addColorStop(1, rgba(base, 0.05));
    g.fillStyle = body; g.beginPath(); g.arc(cx, cy, r, 0, Math.PI * 2); g.fill();
    g.strokeStyle = rgba(base, alive ? 0.5 : 0.2); g.lineWidth = 1.2 * this.d;
    g.beginPath(); g.arc(cx, cy, r * 1.12 + lv * R * 0.08, 0, Math.PI * 2); g.stroke();
  }
}
