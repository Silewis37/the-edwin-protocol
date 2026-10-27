import { ClapDetector } from "./audio.mjs";
const SR = 16000;
let seed = 7; const rnd = () => ((seed = (seed * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff) * 2 - 1;
function buf(sec, noise = 0.003) { const b = new Float32Array(Math.round(sec * SR)); for (let i = 0; i < b.length; i++) b[i] = noise * rnd(); return b; }
function clap(b, t, amp = 0.6) { const s = Math.round(t * SR); for (let i = 0; i < 0.12 * SR && s + i < b.length; i++) b[s + i] += amp * rnd() * Math.exp(-i / (0.012 * SR)); }
function speech(b, t, dur) { const s = Math.round(t * SR); for (let i = 0; i < dur * SR && s + i < b.length; i++) { const env = Math.min(1, i / (0.06 * SR)) * (0.5 + 0.5 * Math.sin(i / SR * 2 * Math.PI * 4)); b[s + i] += 0.25 * env * (Math.sin(i / SR * 2 * Math.PI * 180) + 0.5 * Math.sin(i / SR * 2 * Math.PI * 360) + 0.1 * rnd()); } }
function music(b, t, dur) { const s = Math.round(t * SR); for (let i = 0; i < dur * SR && s + i < b.length; i++) { const beat = (i % (0.5 * SR)); b[s + i] += 0.15 * Math.sin(i / SR * 2 * Math.PI * 110) + 0.1 * Math.sin(i / SR * 2 * Math.PI * 440) + 0.5 * rnd() * Math.exp(-beat / (0.01 * SR)); } }
function slam(b, t) { const s = Math.round(t * SR); for (let i = 0; i < 0.6 * SR && s + i < b.length; i++) b[s + i] += 0.7 * Math.exp(-i / (0.15 * SR)) * (rnd() * 0.5 + Math.sin(i / SR * 2 * Math.PI * 70)); }
function run(b) { let n = 0; const d = new ClapDetector(() => n++); for (let o = 0; o + 320 <= b.length; o += 320) d.feed(b.subarray(o, o + 320)); return n; }
const cases = [];
let b;
b = buf(4); clap(b, 1.5); clap(b, 1.9); cases.push(["double clap", run(b), 1]);
b = buf(4); clap(b, 1.5, 0.15); clap(b, 1.85, 0.15); cases.push(["soft double clap", run(b), 1]);
b = buf(4, 0.02); clap(b, 1.5); clap(b, 2.1); cases.push(["double clap, noisy room", run(b), 1]);
b = buf(4); clap(b, 1.5); cases.push(["single clap", run(b), 0]);
b = buf(4); clap(b, 1.5); clap(b, 1.9); clap(b, 2.3); cases.push(["triple clap / applause", run(b), 0]);
b = buf(4); clap(b, 1.0); clap(b, 2.5); cases.push(["two claps 1.5 s apart", run(b), 0]);
b = buf(6); speech(b, 0.5, 4); cases.push(["speech", run(b), 0]);
b = buf(6); music(b, 0.5, 5); cases.push(["music with a beat", run(b), 0]);
b = buf(4); slam(b, 1.5); slam(b, 2.0); cases.push(["two door slams (ringing)", run(b), 0]);
b = buf(8); speech(b, 0.5, 2); clap(b, 4.0); clap(b, 4.4); cases.push(["talk, then double clap", run(b), 1]);
// claps that ring on in the room (like the owner's recordings: tail audible for 150-350 ms), pairs ~0.45 s apart
function ringing(b, t, amp = 0.35) { const s = Math.round(t * SR); for (let i = 0; i < 0.45 * SR && s + i < b.length; i++) b[s + i] += amp * rnd() * (0.8 * Math.exp(-i / (0.010 * SR)) + 0.2 * Math.exp(-i / (0.13 * SR))); }
b = buf(4); ringing(b, 1.0); ringing(b, 1.45); cases.push(["ringing double clap (room echo)", run(b), 1]);
b = buf(6); ringing(b, 0.8); ringing(b, 1.25); ringing(b, 2.2); ringing(b, 2.65); cases.push(["two ringing double claps 1.4 s apart (2.5 s pause after the first)", run(b), 1]);
b = buf(6); for (let k = 0; k < 7; k++) ringing(b, 0.8 + k * 0.6); cases.push(["steady clapping every 0.6 s", run(b), 0]);
let bad = 0; for (const [n, got, want] of cases) { const ok = got === want; bad += !ok; console.log(ok ? "OK " : "BAD", n, "→", got); }
console.log("bad:", bad);
