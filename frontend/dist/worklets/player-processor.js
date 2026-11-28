class PcmRingBufferPlayerProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    // 2 seconds capacity at 24kHz
    this._capacity = 48000;
    this._ring = new Float32Array(this._capacity);
    this._readIdx = 0;
    this._writeIdx = 0;
    this._available = 0;
    this._speaking = false;

    this.port.onmessage = (event) => {
      const msg = event.data;
      if (!msg || typeof msg !== 'object') return;
      if (msg.type === 'CLEAR_AUDIO') {
        this._readIdx = 0;
        this._writeIdx = 0;
        this._available = 0;
        if (this._speaking) {
          this._speaking = false;
          this.port.postMessage({ type: 'PLAYBACK_STATE', speaking: false, rms: 0 });
        }
        return;
      }
      if (msg.type === 'PUSH_SAMPLES' && msg.samples instanceof Float32Array) {
        const samples = msg.samples;
        for (let i = 0; i < samples.length; i++) {
          if (this._available >= this._capacity) {
            this._readIdx = (this._readIdx + 1) % this._capacity;
            this._available--;
          }
          this._ring[this._writeIdx] = samples[i];
          this._writeIdx = (this._writeIdx + 1) % this._capacity;
          this._available++;
        }
      }
    };
  }

  process(_inputs, outputs) {
    const output = outputs[0];
    if (!output || output.length === 0) {
      return true;
    }
    const channel = output[0];
    let sumSq = 0;
    let played = false;

    for (let i = 0; i < channel.length; i++) {
      if (this._available > 0) {
        const sample = this._ring[this._readIdx];
        this._readIdx = (this._readIdx + 1) % this._capacity;
        this._available--;
        channel[i] = sample;
        sumSq += sample * sample;
        played = true;
      } else {
        channel[i] = 0;
      }
    }

    if (played) {
      this._speaking = true;
      const rms = Math.min(1, Math.sqrt(sumSq / channel.length) * 3.5);
      this.port.postMessage({ type: 'PLAYBACK_STATE', speaking: true, rms });
    } else if (this._speaking && this._available === 0) {
      this._speaking = false;
      this.port.postMessage({ type: 'PLAYBACK_STATE', speaking: false, rms: 0 });
    }

    return true;
  }
}

registerProcessor('vaniops-player-processor', PcmRingBufferPlayerProcessor);
