// Microphone capture + voice activity detection, and ordered playback of Edwin's speech.

export const INTERFACE_RE = /\b1\/2\b|2x2|\binterface\b|focusrite|scarlett|behringer|\bumc\d|presonus|audient|\bmotu\b|prostudio|\bssl ?2|\bvolt\b|minifuse|steinberg|\bur22|goxlr|rodecaster/i;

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
      if (this.silence > 38 || long) this.finish();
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
          src.buffer = buf; src.connect(this.gain); src.onended = res;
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
    this.synthVoice = vs.find((v) => /en-GB/i.test(v.lang) && /male|daniel|arthur|george|ryan/i.test(v.name)) ||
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
