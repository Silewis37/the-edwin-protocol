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
    // outer tick ring
    const ticks = STYLE === "minimal" ? 0 : 120;
    for (let i = 0; i < ticks; i++) {
      const a = (i / ticks) * Math.PI * 2 + t * 0.05;
      const major = i % 10 === 0;
      const r1 = R * (major ? 0.9 : 0.93), r2 = R * 0.97;
      g.strokeStyle = rgba(base, major ? 0.55 : 0.18);
      g.lineWidth = (major ? 2 : 1) * this.d;
      g.beginPath(); g.moveTo(cx + Math.cos(a) * r1, cy + Math.sin(a) * r1); g.lineTo(cx + Math.cos(a) * r2, cy + Math.sin(a) * r2); g.stroke();
    }

    // segmented rotating arcs
    const arcs = STYLE === "minimal" ? [{ r: 0.8, segs: 1, w: 1.5, speed: 0.1, len: 0.96, a: 0.4 }] : [
      { r: 0.8, segs: 3, w: 3, speed: 0.25, len: 0.55, a: 0.55 },
      { r: 0.72, segs: 8, w: 1.5, speed: -0.4, len: 0.6, a: 0.35 },
      { r: 0.64, segs: 2, w: 6, speed: 0.15, len: 0.25, a: 0.25 },
    ];
    const spin = st === "thinking" ? 3.2 : st === "listening" ? 1.6 : st === "speaking" ? 1.3 : 1;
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
    // triangle hint of the Mk VI reactor
    g.strokeStyle = rgba(ARC, alive ? 0.35 : 0.12); g.lineWidth = 1 * this.d;
    g.beginPath();
    for (let k = 0; k < 3; k++) {
      const a = -Math.PI / 2 + (k * Math.PI * 2) / 3 + t * 0.05;
      const px = cx + Math.cos(a) * R * 0.3, py = cy + Math.sin(a) * R * 0.3;
      k ? g.lineTo(px, py) : g.moveTo(px, py);
    }
    g.closePath(); g.stroke();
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
