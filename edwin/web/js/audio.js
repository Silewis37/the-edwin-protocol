// Microphone capture + voice activity detection, and ordered playback of Edwin's speech.

export const INTERFACE_RE = /\b1\/2\b|2x2|\binterface\b|focusrite|scarlett|behringer|\bumc\d|presonus|audient|\bmotu\b|prostudio|\bssl ?2|\bvolt\b|minifuse|steinberg|\bur22|goxlr|rodecaster/i;

// Double-clap detector. Claps are sharp (energy jumps within ~5 ms) and short (gone within ~120 ms); two of them
// 0.18–0.8 s apart, with quiet around them, is very unlike speech, music or TV. "Train my claps" measures the
// user's own claps and tightens these limits around them.
const CLAP_DEFAULTS = { rise: 22, minPeak: -42, minGap: 180, maxGap: 800, decayMax: 140, ringDrop: 9 };

export class ClapDetector {
  constructor(onDouble) {
    this.onDouble = onDouble;
    this.p = { ...CLAP_DEFAULTS };
    this.profileRef = null;
    this.floor = -65;          // background level (dB), tracked slowly
    this.prev = -100;          // previous 5 ms block level
    this.t = 0;                // time in ms
    this.claps = [];           // onset times of recent valid claps
    this.cand = null;          // clap being checked
    this.lastLoud = -1e9;      // last time anything was clearly above the floor
    this.loudStart = -1e9;     // start of the current loud run
    this.prevLoudEnd = -1e9;   // end of the loud run before it
    this.onsets = [];          // times of recent NEW sharp sounds (a fading clap tail isn't one)
    this.cool = 0;
    this.sens = 0;             // -5 … +5 (from the listening-sensitivity slider)
    this.training = null;      // list of measured claps while training
    this.onTrainClap = null;
    this.onDebug = null;       // Settings' clap monitor: why each sharp sound did / didn't count
    this.hist = [-100, -100, -100];   // last 15 ms of block levels
    this.lastNear = 0;
  }
  setProfile(prof) {
    this.profileRef = prof || null;
    this.p = { ...CLAP_DEFAULTS, ...(prof || {}) };
  }
  feed(f) {
    for (let o = 0; o + 80 <= f.length; o += 80) {          // 5 ms blocks at 16 kHz
      let s = 0;
      for (let i = o; i < o + 80; i++) s += f[i] * f[i];
      this.block(10 * Math.log10(s / 80 + 1e-12));
      this.t += 5;
    }
  }
  dbg(kind, info) { try { this.onDebug?.({ kind, t: this.t, ...info }); } catch {} }
  block(db) {
    const t = this.t, tr = !!this.training;
    if (this.pendingNear && t - this.pendingNear.t > 20 && !this.cand) {
      const n = this.pendingNear; this.pendingNear = null; this.dbg("reject", { why: n.why, peak: n.peak });
    }
    const jump = db - Math.min(...this.hist);              // rise over the last 15 ms (real mics smear the attack)
    if (!this.cand && jump > 12 && db > this.floor + 15 && db - this.prev > 5) {
      this.onsets.push(t); if (this.onsets.length > 40) this.onsets.shift();
    }
    // while training, accept anything clap-like so we can measure it
    const P = tr ? { rise: 10, minPeak: -60, ringDrop: 99, decayMax: 220 } : this.p;
    const rise = P.rise - this.sens;
    if (this.cand) {
      const c = this.cand;
      c.peak = Math.max(c.peak, db);
      const age = t - c.at;
      if (age === 5) c.second = db;                       // a clap still rings 5–10 ms in; a key click is gone
      if (age >= 10 && c.second !== undefined && c.peak - c.second > P.ringDrop) {
        this.dbg("reject", { why: "too short — sounded like a click or tap", peak: c.peak });
        this.cand = null; this.markLoud(t); this.push(db); return;
      }
      if (age >= 25 && db < c.peak - 16) {                // decayed fast → it was a clap
        this.cand = null;
        if (tr) {
          this.training.push({ at: c.at, rise: c.peak - c.floor, peak: c.peak, decay: age,
                               drop5: c.second !== undefined ? c.peak - c.second : 0 });
          this.onTrainClap?.(this.training.length);
        } else this.accept(c.at, c.peak, age, c.before);
      } else if (age > P.decayMax) {                      // still loud → speech / music / a bang that rings on
        this.dbg("reject", { why: `kept sounding for over ${P.decayMax} ms — not a clap (speech, music or a bang)`, peak: c.peak });
        this.cand = null; this.claps = []; this.markLoud(t);
      }
    } else if (db > this.floor + rise && db > P.minPeak && jump > 14 && db - this.prev > 5 && t > this.cool) {
      // sharp onset. When did the room last make noise? Ignore the clap's own lead-in (browser voice processing
      // smears the attack over ~10 ms), i.e. a loud run that only started in the last 20 ms.
      this.pendingNear = null;
      // the last new sound before this clap's own lead-in (its first 25 ms)
      const before = this.onsetBefore(t - 25);
      this.cand = { at: t, peak: db, floor: this.floor, before };
    } else if (db > this.floor + 12) {
      if (jump > 12 && db - this.prev > 5 && t - this.lastNear > 400 && !tr) {
        this.lastNear = t;
        const need = Math.max(this.floor + rise, P.minPeak);
        // report it only if no real clap follows within 20 ms (it may just be a clap's lead-in)
        this.pendingNear = { t, why: db <= need ? `too quiet — ${Math.round(db)} dB, needs ${Math.round(need)} dB (clap louder, move closer, or raise sensitivity)`
          : "not sharp enough at the start", peak: db };
      }
      this.markLoud(t);
    }
    // learn the room: follow quieter levels quickly, louder ones slowly (a clap barely moves it)
    if (!this.cand) this.floor += (db - this.floor) * (db < this.floor ? 0.05 : 0.004);
    if (!Number.isFinite(this.floor)) this.floor = -65;
    this.push(db);
    if (tr) return;
    // two claps, then stillness → fire (wait longer than the rhythm so a third clap can cancel it)
    if (this.claps.length === 2 && !this.cand &&
        t - this.claps[1] > Math.min(950, Math.max(350, (this.claps[1] - this.claps[0]) * 1.4))) {
      if (!this.onsetBetween(this.claps[1] + 25, t)) { this.cool = t + 2500; this.dbg("double", {}); this.onDouble(); }
      else this.dbg("reject", { why: "other sound right after the second clap" });
      this.claps = [];
    }
    if (this.claps.length === 1 && t - this.claps[0] > this.p.maxGap + 100) this.claps = [];
  }
  push(db) { this.prev = db; this.hist.shift(); this.hist.push(db); }
  onsetBefore(t) { for (let i = this.onsets.length - 1; i >= 0; i--) if (this.onsets[i] < t) return this.onsets[i]; return -1e9; }
  onsetBetween(a, b) { return this.onsets.some((x) => x > a && x < b); }
  markLoud(t) {
    if (t - this.lastLoud > 10) { this.prevLoudEnd = this.lastLoud; this.loudStart = t; }
    this.lastLoud = t;
  }
  accept(at, peak = 0, decay = 0, before = -1e9) {
    if (this.claps.length === 0 || this.claps.length >= 2) {
      if (at - before < 250 && this.claps.length === 0) {   // the room wasn't quiet before the first clap
        this.dbg("reject", { why: "clap, but there was other sound just before it", peak }); return;
      }
    }
    this.dbg("clap", { peak: Math.round(peak), decay, n: this.claps.length + 1 });
    if (this.claps.length === 1) {
      const gap = at - this.claps[0];
      const first = this.first || {};
      // the two claps of a double clap sound alike (same hands, same distance); random clicks don't
      const alike = Math.abs(peak - (first.peak ?? peak)) <= (this.p.pairDb || 9) &&
        Math.abs(decay - (first.decay ?? decay)) <= Math.max(45, (first.decay ?? decay) * 1.2);
      if (gap < this.p.minGap || gap > this.p.maxGap || !alike) {
        this.dbg("reject", { why: !alike ? "the two claps sounded too different" : `claps ${Math.round(gap)} ms apart (needs ${this.p.minGap}–${this.p.maxGap})` });
        this.claps = [at]; this.first = { peak, decay }; return;
      }
      // nothing loud between the two claps (other than the first clap's own tail)
      if (before > this.claps[0] + 25) {
        this.dbg("reject", { why: "another sound came between the two claps" });
        this.claps = at - before >= 250 ? [at] : []; this.first = { peak, decay }; return;
      }
      this.claps.push(at);
    } else if (this.claps.length >= 2) {
      this.dbg("reject", { why: "three or more claps — clap exactly twice" });
      this.claps = [];                                     // three or more: applause / clatter
      this.cool = this.t + 800;
    } else {
      this.claps = [at]; this.first = { peak, decay };
    }
  }

  // ── training ──
  startTraining(onClap) { this.training = []; this.onTrainClap = onClap; this.cand = null; this.claps = []; }
  finishTraining() {
    const c = this.training || [];
    this.training = null; this.onTrainClap = null;
    const gaps = [];
    for (let i = 1; i < c.length; i++) { const g = c[i].at - c[i - 1].at; if (g >= 120 && g <= 1100) { gaps.push(g); i++; } }
    if (c.length < 6 || gaps.length < 2) {
      return { ok: false, heard: c.length, message: c.length < 6
        ? `I only heard ${c.length} clap${c.length === 1 ? "" : "s"}. Clap a little louder or closer to the mic and try again.`
        : "I heard claps but not clear pairs. Clap twice quickly, pause for a second, and repeat." };
    }
    // keep the typical claps (drop the weakest/oddest quarter), then add a safety margin
    const q = (arr, f) => { const a = [...arr].sort((x, y) => x - y); return a[Math.max(0, Math.min(a.length - 1, Math.floor(f * (a.length - 1))))]; };
    const clamp = (v, lo, hi) => Math.max(lo, Math.min(hi, v));
    const prof = {
      // loudness and shape: only ever LOOSEN the defaults (to fit soft or ringing claps), never tighten them —
      // one short training session doesn't show the full range of someone's claps
      rise: Math.round(Math.min(CLAP_DEFAULTS.rise, clamp(q(c.map((x) => x.rise), 0.1) - 6, 10, 26))),
      minPeak: Math.round(Math.min(CLAP_DEFAULTS.minPeak, clamp(q(c.map((x) => x.peak), 0.1) - 12, -60, -20))),
      decayMax: Math.round(Math.max(CLAP_DEFAULTS.decayMax, clamp(q(c.map((x) => x.decay), 0.9) * 1.8 + 25, 70, 220))),
      ringDrop: Math.round(Math.max(CLAP_DEFAULTS.ringDrop, clamp(q(c.map((x) => x.drop5), 0.9) + 4, 6, 20))),
      pairDb: Math.round(Math.max(9, clamp((q(c.map((x) => x.peak), 0.9) - q(c.map((x) => x.peak), 0.1)) + 5, 6, 14))),
      // rhythm: learned, with generous margins (this is what separates your double clap from other sounds)
      minGap: Math.round(clamp(Math.min(...gaps) * 0.6, 120, 400)),
      maxGap: Math.round(clamp(Math.max(...gaps) * 1.5, 400, 1000)),
      trained: Date.now(), claps: c.length,
    };
    return { ok: true, heard: c.length, pairs: gaps.length, profile: prof,
      message: `Learned from ${c.length} claps (${gaps.length} pairs, about ${Math.round(gaps.reduce((a, b) => a + b, 0) / gaps.length)} ms apart).` };
  }
}

export class Mic {
  constructor({ onUtterance, onLevel, onSpeechStart }) {
    this.onUtterance = onUtterance;
    this.onLevel = onLevel || (() => {});
    this.onSpeechStart = onSpeechStart || (() => {});
    this.ctx = null; this.node = null; this.stream = null;
    this.active = false;          // VAD listening (wake / open modes)
    this.manual = false;          // push-to-talk recording
    this.noise = -60;             // adaptive noise floor (dB)
    this.pre = [];                // pre-roll frames
    this.buf = [];
    this.speaking = false;
    this.silence = 0;
    this.loud = 0;
    this.playbackLevel = () => -100; // set by Player to suppress echo triggers
    this.lastUtterance = null;
    // per-device preferences (Settings → Voice → This device)
    this.prefs = { deviceId: "", echo: true, noise: true, agc: true, sensitivity: 0, channel: "auto", duplex: "auto" };
    this.isPlaying = () => false;   // set by the app: is Edwin's voice coming out of the speakers?
    this.onDoubleClap = null;       // set by the app (wake from standby)
    this.claps = new ClapDetector(() => { if (!this.isPlaying()) this.onDoubleClap?.(); });
    this.quietUntil = 0;            // ignore the room until then (echo tail after Edwin stops talking)
  }

  get running() { return !!this.ctx && this.ctx.state === "running"; }

  // Is the browser actually cancelling echo on this mic? (Off for interface inputs 2/mix and when switched off.)
  get echoCancelled() {
    const t = this.stream?.getAudioTracks()[0];
    try { return !!t && t.getSettings().echoCancellation === true; } catch { return false; }
  }

  // Stop listening while Edwin talks? "half" always, "full" never, "auto" when echo isn't being cancelled.
  get halfDuplex() {
    const d = this.prefs.duplex || "auto";
    return d === "half" || (d === "auto" && !this.echoCancelled);
  }

  // Browsers start audio "suspended" until the page gets a click/keypress. Call on any user gesture.
  async resume() {
    if (this.ctx && this.ctx.state !== "running") { try { await this.ctx.resume(); } catch {} }
    this.onState?.(this.running);
    return this.running;
  }

  async start() {
    if (this.ctx) { await this.resume(); return; }
    const p = this.prefs;
    // A specific interface input needs the raw multichannel signal: browsers' voice processing keeps only input 1.
    const raw = p.channel === "2" || p.channel === "mix";   // input 1 keeps echo cancellation (browsers keep input 1)
    const audio = raw
      ? { echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: { ideal: 2 } }
      : { echoCancellation: p.echo, noiseSuppression: p.noise, autoGainControl: p.agc };
    if (p.deviceId) audio.deviceId = { exact: p.deviceId };
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio });
    } catch (e) {
      if (p.deviceId && (e.name === "OverconstrainedError" || e.name === "NotFoundError")) {
        delete audio.deviceId; // chosen mic unplugged → fall back to the default
        this.stream = await navigator.mediaDevices.getUserMedia({ audio });
        this.onFallback?.();
      } else throw e;
    }
    this.deviceLabel = this.stream.getAudioTracks()[0]?.label || "";
    // Audio interfaces (e.g. "MIC In 1/2 (Maono ProStudio 2x2)") deliver inputs 1 and 2 as left/right. With voice
    // processing on, browsers keep only input 1 — so in automatic mode take the raw stereo and use the louder input.
    if (!raw && (p.channel || "auto") === "auto" && INTERFACE_RE.test(this.deviceLabel)) {
      this.stream.getTracks().forEach((t) => t.stop());
      const rawAudio = { echoCancellation: false, noiseSuppression: false, autoGainControl: false, channelCount: { ideal: 2 } };
      if (audio.deviceId) rawAudio.deviceId = audio.deviceId;
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: rawAudio });
      this.interfaceMode = true;
    }
    this.ctx = new AudioContext();
    await this.ctx.audioWorklet.addModule("/static/js/worklet.js");
    const src = this.ctx.createMediaStreamSource(this.stream);
    this.channels = src.channelCount;
    this.node = new AudioWorkletNode(this.ctx, "edwin-capture", {
      channelCount: Math.max(1, Math.min(src.channelCount || 1, 8)), channelCountMode: "explicit",
      channelInterpretation: "discrete", processorOptions: { channel: p.channel || "auto" } });
    this.node.port.onmessage = (e) => this.frame(e.data);
    src.connect(this.node);
    // keep the graph pulling without audible output
    const sink = this.ctx.createGain(); sink.gain.value = 0;
    this.node.connect(sink).connect(this.ctx.destination);
    this.ctx.onstatechange = () => this.onState?.(this.running);
    // the track can be muted/ended by the OS (mic unplugged, another app took exclusive control)
    const track = this.stream.getAudioTracks()[0];
    if (track) {
      track.onended = () => this.onTrackProblem?.("ended");
      track.onmute = () => this.onTrackProblem?.("muted");
    }
    await this.resume();
  }

  async restart() {
    const wasActive = this.active;
    const live = !!this.ctx;
    this.stopStream();
    if (live) { await this.start(); this.active = wasActive; }
  }

  stopStream() {
    this.stream?.getTracks().forEach((t) => t.stop());
    this.ctx?.close();
    this.ctx = this.node = this.stream = null;
  }

  stop() {
    this.active = false; this.manual = false;
    this.stream?.getTracks().forEach((t) => t.stop());
    this.ctx?.close();
    this.ctx = this.node = this.stream = null;
  }

  frame(f) {
    let s = 0;
    for (let i = 0; i < f.length; i++) {
      if (!Number.isFinite(f[i])) f[i] = 0;   // one bad sample must never silence the meter / VAD
      s += f[i] * f[i];
    }
    const db = 10 * Math.log10(s / f.length + 1e-10);
    if (!Number.isFinite(db)) return;   // never let a bad frame poison the noise floor
    if (this.recorder) { this.recorder.push(f.slice(0)); if (this.recorder.length > 500) this.recorder.shift(); }
    if (this.onDoubleClap || this.claps.training) {
      if (this.claps.profileRef !== (this.prefs.clapProfile || null)) this.claps.setProfile(this.prefs.clapProfile);
      this.claps.sens = this.prefs.sensitivity || 0;
      this.claps.feed(f);
    }
    this.onLevel(Math.max(0, Math.min(1, (db + 72) / 55)));  // shows quiet interface signals too
    if (this.manual) { this.buf.push(f); return; }
    if (!this.active) return;
    if (this.halfDuplex && (this.isPlaying() || performance.now() < this.quietUntil)) {
      // Edwin is talking through speakers without echo cancellation: anything heard now is mostly himself.
      if (this.speaking) { this.speaking = false; this.loud = 0; this.buf = []; }
      this.pre = [];
      return;
    }
    // While Edwin talks, require clearly-louder speech (barge-in) to avoid hearing himself.
    const echoGuard = this.playbackLevel() > -50 ? 14 : 0;
    const sens = -(this.prefs.sensitivity || 0) * 1.5; // +5 = much more sensitive, -5 = needs louder speech
    if (!Number.isFinite(this.noise)) this.noise = -60;
    if (!this.speaking) this.noise = db < this.noise ? db * 0.2 + this.noise * 0.8 : db * 0.01 + this.noise * 0.99;
    const thresh = Math.max(this.noise + 11 + echoGuard + sens, -58 + sens);
    if (!this.speaking) {
      this.pre.push(f); if (this.pre.length > 15) this.pre.shift();
      this.loud = db > thresh ? this.loud + 1 : 0;
      if (this.loud >= 3) {
        this.speaking = true; this.silence = 0;
        this.buf = this.pre.slice(); this.pre = [];
        this.onSpeechStart();
      }
    } else {
      this.buf.push(f);
      this.silence = db < this.noise + 7 + echoGuard ? this.silence + 1 : 0;
      const long = this.buf.length > 50 * 25; // 25 s cap
      const endFrames = Math.round((Number(this.prefs.endPause) || 760) / 20);   // 20 ms frames
      if (this.silence > endFrames || long) this.finish();
    }
  }

  finish() {
    this.speaking = false; this.loud = 0;
    const frames = this.buf; this.buf = [];
    const voiced = frames.length - this.silence;
    if (voiced < 16) return; // < ~0.3 s: a click, not speech
    this.emit(frames);
  }

  pttStart() { this.buf = []; this.manual = true; }
  pttStop() {
    this.manual = false;
    const frames = this.buf; this.buf = [];
    if (frames.length > 10) this.emit(frames);
  }

  emit(frames) {
    const pcm = new Int16Array(frames.length * 320);
    frames.forEach((f, k) => { for (let i = 0; i < 320; i++) pcm[k * 320 + i] = Math.max(-1, Math.min(1, f[i])) * 32767; });
    this.lastUtterance = { pcm, at: Date.now() };
    this.onUtterance(b64(pcm.buffer), pcm.length / 16000);
  }

  // Record a fixed take (voice enrollment / identification tests)
  record(seconds) {
    return new Promise((resolve) => {
      this.pttStart();
      setTimeout(() => {
        this.manual = false;
        const frames = this.buf; this.buf = [];
        const pcm = new Int16Array(frames.length * 320);
        frames.forEach((f, k) => { for (let i = 0; i < 320; i++) pcm[k * 320 + i] = Math.max(-1, Math.min(1, f[i])) * 32767; });
        resolve(b64(pcm.buffer));
      }, seconds * 1000);
    });
  }
}

export async function listDevices() {
  try {
    const all = await navigator.mediaDevices.enumerateDevices();
    return { inputs: all.filter((d) => d.kind === "audioinput"), outputs: all.filter((d) => d.kind === "audiooutput") };
  } catch { return { inputs: [], outputs: [] }; }
}

export function b64(buf) {
  const bytes = new Uint8Array(buf);
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s);
}

export class Player {
  constructor({ onStart, onIdle, onLevel }) {
    this.ctx = null; this.analyser = null;
    this.queue = []; this.playing = false; this.current = null;
    this.onStart = onStart || (() => {}); this.onIdle = onIdle || (() => {}); this.onLevel = onLevel || (() => {});
    this.turnEnded = true;
    this.data = null;
    this.synthVoice = null;
  }
  ensure() {
    if (this.ctx) return;
    this.ctx = new AudioContext();
    this.analyser = this.ctx.createAnalyser();
    this.analyser.fftSize = 512;
    this.gain = this.ctx.createGain();
    this.gain.connect(this.analyser).connect(this.ctx.destination);
    this.data = new Uint8Array(this.analyser.frequencyBinCount);
    let fx = "off";
    try { fx = JSON.parse(localStorage.getItem("edwin.voiceFx") || '"off"'); } catch {}
    this.setFx(fx);
  }

  // Optional voice effect. "jarvis": the clean, slightly digital polish of an AI voice in a workshop —
  // tighter low end, crisp presence, a faint shimmer and a short room. Subtle on purpose.
  setFx(mode) {
    this.fxMode = mode || "off";
    if (!this.ctx) return;
    try { this.input?.disconnect(); } catch {}
    (this.fxNodes || []).forEach((n) => { try { n.stop?.(); n.disconnect(); } catch {} });
    this.fxNodes = [];
    if (this.fxMode !== "jarvis") { this.input = this.gain; return; }
    const c = this.ctx, keep = (n) => (this.fxNodes.push(n), n);
    const input = keep(c.createGain());
    const hp = keep(new BiquadFilterNode(c, { type: "highpass", frequency: 110, Q: 0.7 }));
    const low = keep(new BiquadFilterNode(c, { type: "lowshelf", frequency: 250, gain: -1.5 }));
    const pres = keep(new BiquadFilterNode(c, { type: "peaking", frequency: 3000, Q: 0.9, gain: 3 }));
    const air = keep(new BiquadFilterNode(c, { type: "highshelf", frequency: 7500, gain: 2.5 }));
    const comp = keep(new DynamicsCompressorNode(c, { threshold: -20, ratio: 3, attack: 0.003, release: 0.15, knee: 6 }));
    input.connect(hp).connect(low).connect(pres).connect(air).connect(comp);
    const out = keep(c.createGain()); out.connect(this.gain);
    const dry = keep(new GainNode(c, { gain: 0.92 })); comp.connect(dry).connect(out);
    // shimmer: a very light, slowly modulated doubling (chorus)
    const dly = keep(new DelayNode(c, { delayTime: 0.012, maxDelayTime: 0.05 }));
    const lfo = keep(new OscillatorNode(c, { frequency: 0.3 })), depth = keep(new GainNode(c, { gain: 0.0012 }));
    lfo.connect(depth).connect(dly.delayTime); lfo.start();
    const sh = keep(new GainNode(c, { gain: 0.12 })); comp.connect(dly).connect(sh).connect(out);
    // short room: generated 0.4 s impulse
    const len = Math.floor(c.sampleRate * 0.4), ir = c.createBuffer(2, len, c.sampleRate);
    for (let ch = 0; ch < 2; ch++) { const d = ir.getChannelData(ch); for (let i = 0; i < len; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / len, 3); }
    const conv = keep(new ConvolverNode(c, { buffer: ir })), wet = keep(new GainNode(c, { gain: 0.1 }));
    comp.connect(conv).connect(wet).connect(out);
    this.input = input;
  }
  unlock() { this.ensure(); if (this.ctx.state === "suspended") this.ctx.resume(); if (this.sinkId) this.setSink(this.sinkId); }

  // Route Edwin's voice to a chosen speaker/headset (Chrome/Edge). Browser-voice fallback uses the system default.
  async setSink(id) {
    this.sinkId = id || "";
    if (!this.ctx || typeof this.ctx.setSinkId !== "function") return false;
    try { await this.ctx.setSinkId(this.sinkId); return true; } catch { return false; }
  }

  level() {
    if (speechSynthesis.speaking) return -30;
    if (!this.analyser || !this.playing) return -100;
    this.analyser.getByteTimeDomainData(this.data);
    let s = 0;
    for (const v of this.data) { const x = (v - 128) / 128; s += x * x; }
    return 10 * Math.log10(s / this.data.length + 1e-10);
  }
  spectrum() {
    if (!this.analyser || !this.playing) return null;
    const f = new Uint8Array(this.analyser.frequencyBinCount);
    this.analyser.getByteFrequencyData(f);
    return f;
  }

  enqueueAudio(b64data, seq) { this.queue.push({ kind: "audio", data: b64data, seq }); this.turnEnded = false; this.pump(); }
  enqueueText(text, seq) { this.queue.push({ kind: "text", text, seq }); this.turnEnded = false; this.pump(); }
  endTurn() { this.turnEnded = true; if (!this.playing && !this.queue.length) this.onIdle(); }

  stop() {
    this.queue = [];
    try { this.current?.stop(); } catch {}
    speechSynthesis.cancel();
    this.playing = false; this.current = null;
    this.onIdle();
  }

  async pump() {
    if (this.playing || !this.queue.length) return;
    this.ensure();
    const item = this.queue.shift();
    this.playing = true;
    this.onStart();
    try {
      if (item.kind === "audio") {
        const bytes = Uint8Array.from(atob(item.data), (c) => c.charCodeAt(0));
        const buf = await this.ctx.decodeAudioData(bytes.buffer);
        await new Promise((res) => {
          const src = this.ctx.createBufferSource();
          src.buffer = buf; src.connect(this.input || this.gain); src.onended = res;
          this.current = src; src.start();
        });
      } else {
        await new Promise((res) => {
          const u = new SpeechSynthesisUtterance(item.text);
          u.voice = this.pickVoice(); u.rate = 1.04; u.pitch = 0.95;
          u.onend = res; u.onerror = res;
          speechSynthesis.speak(u);
        });
      }
    } catch (e) { console.warn("playback", e); }
    this.playing = false; this.current = null;
    if (this.queue.length) this.pump();
    else if (this.turnEnded) this.onIdle();
  }
  pickVoice() {
    if (this.synthVoice) return this.synthVoice;
    const vs = speechSynthesis.getVoices();
    let chosen = "";
    try { chosen = JSON.parse(localStorage.getItem("edwin.browserVoice") || '""'); } catch {}
    // a voice the user picked; otherwise prefer voices installed on this computer (offline) over online ones
    const local = vs.filter((v) => v.localService);
    this.synthVoice = (chosen && vs.find((v) => v.name === chosen)) ||
      local.find((v) => /en-GB/i.test(v.lang) && /male|daniel|arthur|george|ryan|thomas/i.test(v.name)) ||
      local.find((v) => /en-GB/i.test(v.lang)) || local.find((v) => /^en/i.test(v.lang)) ||
      vs.find((v) => /en-GB/i.test(v.lang) && /male|daniel|arthur|george|ryan/i.test(v.name)) ||
      vs.find((v) => /en-GB/i.test(v.lang)) || vs.find((v) => /^en/i.test(v.lang)) || null;
    return this.synthVoice;
  }
}

// Browser speech recognition fallback (when Whisper isn't installed on the Edwin machine).
export class BrowserSTT {
  constructor(onFinal) {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    this.ok = !!SR;
    if (!SR) return;
    this.r = new SR();
    this.r.continuous = true; this.r.interimResults = false; this.r.lang = "en-US";
    this.r.onresult = (e) => { for (let i = e.resultIndex; i < e.results.length; i++) if (e.results[i].isFinal) onFinal(e.results[i][0].transcript.trim()); };
    this.r.onend = () => { if (this.on) try { this.r.start(); } catch {} };
  }
  start() { if (!this.ok || this.on) return; this.on = true; try { this.r.start(); } catch {} }
  stop() { this.on = false; try { this.r?.stop(); } catch {} }
}

export function chime(kind = "wake") {
  try {
    const ctx = new AudioContext();
    const notes = kind === "wake" ? [880, 1320] : kind === "done" ? [1320, 880] : [660];
    notes.forEach((f, i) => {
      const o = ctx.createOscillator(), g = ctx.createGain();
      o.type = "sine"; o.frequency.value = f;
      g.gain.setValueAtTime(0, ctx.currentTime + i * 0.09);
      g.gain.linearRampToValueAtTime(0.08, ctx.currentTime + i * 0.09 + 0.02);
      g.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + i * 0.09 + 0.22);
      o.connect(g).connect(ctx.destination);
      o.start(ctx.currentTime + i * 0.09); o.stop(ctx.currentTime + i * 0.09 + 0.25);
    });
    setTimeout(() => ctx.close(), 800);
  } catch {}
}
