class MicCaptureProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this._chunkSize = 2048;
    this._buffer = new Float32Array(this._chunkSize);
    this._offset = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || input.length === 0) {
      return true;
    }
    const channelData = input[0];
    if (!channelData || channelData.length === 0) {
      return true;
    }

    for (let i = 0; i < channelData.length; i++) {
      this._buffer[this._offset++] = channelData[i];
      if (this._offset >= this._chunkSize) {
        let sumSq = 0;
        for (let j = 0; j < this._chunkSize; j++) {
          const s = this._buffer[j];
          sumSq += s * s;
        }
        const rms = Math.min(1, Math.sqrt(sumSq / this._chunkSize) * 3.5);
        const packet = new Float32Array(this._buffer);
        this.port.postMessage(
          { type: 'PCM_FLOAT32', samples: packet, rms },
          [packet.buffer]
        );
        this._offset = 0;
      }
    }
    return true;
  }
}

registerProcessor('vaniops-mic-processor', MicCaptureProcessor);
