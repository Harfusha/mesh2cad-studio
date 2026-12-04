import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";

interface AudioEvent { kind: string; value?: number; time?: number }
interface AuditoryApi {
  start(): boolean;
  stop(): void;
  isActive(): boolean;
  toggle(): boolean;
  updateDeviation(deviationMm: number | null | undefined, toleranceMm: number | null | undefined): void;
}
interface AudioTestContext extends vm.Context {
  window: { AudioContext?: typeof FakeAudioContext; Scan2CADAuditoryInspection?: AuditoryApi };
}

class FakeAudioParam {
  readonly events: AudioEvent[] = [];
  setValueAtTime(value: number, time: number): void { this.events.push({ kind: "set", value, time }); }
  cancelScheduledValues(time: number): void { this.events.push({ kind: "cancel", time }); }
  linearRampToValueAtTime(value: number, time: number): void { this.events.push({ kind: "linear", value, time }); }
  exponentialRampToValueAtTime(value: number, time: number): void { this.events.push({ kind: "exponential", value, time }); }
}

class FakeAudioNode { connect(_destination: unknown): void {} }
class FakeOscillator extends FakeAudioNode {
  type = "sine";
  readonly frequency = new FakeAudioParam();
  started = false;
  start(): void { this.started = true; }
}
class FakeFilter extends FakeAudioNode {
  type = "lowpass";
  readonly frequency = new FakeAudioParam();
}
class FakeGain extends FakeAudioNode { readonly gain = new FakeAudioParam(); }
class FakeAudioContext {
  static lastCreated: FakeAudioContext | null = null;
  currentTime = 1;
  state: AudioContextState = "running";
  readonly destination = {};
  readonly oscillator = new FakeOscillator();
  readonly filter = new FakeFilter();
  readonly gain = new FakeGain();
  constructor() { FakeAudioContext.lastCreated = this; }
  createOscillator(): FakeOscillator { return this.oscillator; }
  createBiquadFilter(): FakeFilter { return this.filter; }
  createGain(): FakeGain { return this.gain; }
  resume(): Promise<void> { this.state = "running"; return Promise.resolve(); }
}

function createAudioApi(): AuditoryApi | undefined {
  FakeAudioContext.lastCreated = null;
  const context = { window: { AudioContext: FakeAudioContext } } as AudioTestContext;
  context["globalThis"] = context;
  vm.runInNewContext(readFileSync(path.resolve("web/dist/audio-inspection.js"), "utf8"), context);
  return context.window.Scan2CADAuditoryInspection;
}

test("audio inspection maps signed deviation to bounded tones and stops cleanly", () => {
  const api = createAudioApi();
  assert.ok(api);
  assert.equal(api.start(), true);
  assert.equal(api.isActive(), true);
  const audio = FakeAudioContext.lastCreated;
  assert.ok(audio);
  assert.equal(audio.oscillator.started, true);

  api.updateDeviation(0.1, 0.01);
  assert.equal(audio.oscillator.frequency.events.at(-1)?.value, 467);
  api.updateDeviation(-10, 0.01);
  assert.equal(audio.oscillator.frequency.events.at(-1)?.value, 180);
  api.updateDeviation(Number.NaN, 0.01);
  assert.equal(audio.gain.gain.events.at(-1)?.value, 0);

  assert.equal(api.toggle(), false);
  assert.equal(api.isActive(), false);
});

test("audio inspection fails closed when Web Audio is unavailable", () => {
  const context = { window: {} } as AudioTestContext;
  context["globalThis"] = context;
  vm.runInNewContext(readFileSync(path.resolve("web/dist/audio-inspection.js"), "utf8"), context);
  const api = context.window.Scan2CADAuditoryInspection;
  assert.ok(api);
  assert.equal(api.start(), false);
  assert.equal(api.toggle(), false);
  assert.equal(api.isActive(), false);
});
