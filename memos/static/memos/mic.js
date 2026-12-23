// 마이크 소리를 1024칸(약 0.02초)씩 묶어 화면 쪽으로 넘긴다
class Mic extends AudioWorkletProcessor {
  block = new Float32Array(1024);
  filled = 0;
  on = true;
  constructor() { super(); this.port.onmessage = () => { this.on = false; }; }
  process([[channel]]) {
    if (channel) {
      this.block.set(channel, this.filled);
      this.filled += channel.length;
      if (this.filled === this.block.length) { this.port.postMessage(this.block.slice()); this.filled = 0; }
    }
    return this.on;
  }
}
registerProcessor('mic', Mic);
