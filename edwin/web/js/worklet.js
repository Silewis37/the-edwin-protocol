// AudioWorklet: resamples the microphone to 16 kHz mono and posts 20 ms frames.
class Capture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / 16000;
    this.pos = 0;
    this.frame = new Float32Array(320);
    this.n = 0;
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    // Linear-interpolating decimator with a tiny box filter (adequate for speech).
    while (this.pos < ch.length - 1) {
      const i = this.pos | 0, f = this.pos - i;
      const a = ch[i], b = ch[i + 1];
      const prev = i > 0 ? ch[i - 1] : a;
      this.frame[this.n++] = (a * (1 - f) + b * f) * 0.75 + prev * 0.25;
      if (this.n === 320) {
        this.port.postMessage(this.frame.slice(0));
        this.n = 0;
      }
      this.pos += this.ratio;
    }
    this.pos -= ch.length;
    return true;
  }
}
registerProcessor("edwin-capture", Capture);
