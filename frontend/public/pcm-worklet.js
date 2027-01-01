// AudioWorkletProcessor: downsamples microphone Float32 audio to 16 kHz mono Int16 PCM (~100 ms frames).
const TARGET_SAMPLE_RATE = 16000;
const CHUNK_SAMPLES = 1600; // 100 ms @ 16 kHz -> 3200 bytes PCM16

class Pcm16WorkletProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this._buffer = new Int16Array(CHUNK_SAMPLES);
    this._offset = 0;
    this._ratio = sampleRate / TARGET_SAMPLE_RATE;
    this._phase = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0] || !input[0].length) return true;
    const channel = input[0];

    while (this._phase < channel.length) {
      const idx = Math.floor(this._phase);
      const s = Math.max(-1, Math.min(1, channel[idx] || 0));
      this._buffer[this._offset++] = s < 0 ? s * 0x8000 : s * 0x7fff;

      if (this._offset >= CHUNK_SAMPLES) {
        const out = this._buffer.buffer.slice(0);
        this.port.postMessage(out, [out]);
        this._buffer = new Int16Array(CHUNK_SAMPLES);
        this._offset = 0;
      }
      this._phase += this._ratio;
    }
    this._phase -= channel.length;
    return true;
  }
}

registerProcessor("pcm16-worklet-processor", Pcm16WorkletProcessor);
