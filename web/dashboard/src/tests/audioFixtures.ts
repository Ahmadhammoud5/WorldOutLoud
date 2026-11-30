import { vi } from 'vitest';

// Synthetic signals only: these tests use no real microphone or speech model.
export const RATE = 16000;
export const tone = (seconds: number, amplitude = 0.2) => Float32Array.from({ length: Math.round(seconds * RATE) }, (_, i) => amplitude * Math.sin(2 * Math.PI * 220 * i / RATE));
export const noise = (seconds: number, amplitude = 0.003) => Float32Array.from({ length: Math.round(seconds * RATE) }, () => (Math.random() * 2 - 1) * amplitude);
export const join = (...parts: Float32Array[]) => { const out = new Float32Array(parts.reduce((n, p) => n + p.length, 0)); let o = 0; for (const p of parts) { out.set(p, o); o += p.length; } return out; };

/** Minimal Web Audio stand-in driven by explicit synthetic sample chunks. */
export class FakeAudioContext {
  static instances: FakeAudioContext[] = [];
  sampleRate = RATE; destination = {}; closed = false;
  processor?: { onaudioprocess: ((event: { inputBuffer: { getChannelData: () => Float32Array } }) => void) | null };
  constructor() { FakeAudioContext.instances.push(this); }
  resume() { return Promise.resolve(); }
  close() { this.closed = true; return Promise.resolve(); }
  createMediaStreamSource() { return { connect: vi.fn(), disconnect: vi.fn() }; }
  createGain() { return { gain: { value: 1 }, connect: vi.fn(), disconnect: vi.fn() }; }
  createScriptProcessor() { const node = { onaudioprocess: null, connect: vi.fn(), disconnect: vi.fn() }; this.processor = node; return node; }
  feed(samples: Float32Array) {
    for (let i = 0; i < samples.length; i += 2048) {
      const chunk = samples.slice(i, i + 2048);
      this.processor?.onaudioprocess?.({ inputBuffer: { getChannelData: () => chunk } });
    }
  }
}
