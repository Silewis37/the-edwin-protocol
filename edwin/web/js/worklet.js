// AudioWorklet: picks/mixes input channels, resamples to 16 kHz mono and posts 20 ms frames.
// channel mode: "auto" (loudest channel per block — works for interfaces with the mic on input 2),
//               "1" / "2" (a specific interface input), "mix" (sum of all channels).
class Capture extends AudioWorkletProcessor {
  constructor(opts) {
    super();
    this.ratio = sampleRate / 16000;
    this.pos = 0;
    this.frame = new Float32Array(320);
    this.n = 0;
    this.last = 0;
    this.last2 = 0;
    this.mode = (opts && opts.processorOptions && opts.processorOptions.channel) || "auto";
    this.mono = new Float32Array(128);
    this.port.onmessage = (e) => { if (e.data && e.data.channel) this.mode = e.data.channel; };
  }

  pick(chans) {
    const len = chans[0].length;
    if (this.mono.length !== len) this.mono = new Float32Array(len);
    const m = this.mono;
    if (chans.length === 1) return chans[0];
    if (this.mode === "1") return chans[0];
    if (this.mode === "2") return chans[1] || chans[0];
    if (this.mode === "mix") {
      for (let i = 0; i < len; i++) {
        let s = 0;
        for (const c of chans) s += c[i];
        m[i] = Math.max(-1, Math.min(1, s));
      }
      return m;
    }
    // auto: use whichever channel carries the most energy in this block
    let best = chans[0], bestE = -1;
    for (const c of chans) {
      let e = 0;
      for (let i = 0; i < len; i++) e += c[i] * c[i];
      if (e > bestE) { bestE = e; best = c; }
    }
    return best;
  }

  process(inputs) {
    const chans = inputs[0];
    if (!chans || !chans.length || !chans[0]) return true;
    const ch = this.pick(chans);
    // Linear-interpolating decimator with a tiny box filter (adequate for speech).
    while (this.pos < ch.length - 1) {
      const i = Math.floor(this.pos), f = this.pos - i;
      // i can be -1 at a block boundary: use the last sample of the previous block
      const a = i >= 0 ? ch[i] : this.last, b = ch[i + 1];
      const prev = i > 0 ? ch[i - 1] : i === 0 ? this.last : this.last2;
      this.frame[this.n++] = (a * (1 - f) + b * f) * 0.75 + prev * 0.25;
      if (this.n === 320) {
        this.port.postMessage(this.frame.slice(0));
        this.n = 0;
      }
      this.pos += this.ratio;
    }
    this.pos -= ch.length;
    this.last2 = ch[ch.length - 2] || 0;
    this.last = ch[ch.length - 1] || 0;
    return true;
  }
}
registerProcessor("edwin-capture", Capture);
