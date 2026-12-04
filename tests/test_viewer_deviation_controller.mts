import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';

interface Heatmap {
  points: [number, number, number][];
  groups: [number, number, number][][];
  totalCount: number;
  maxDeviationMm: number;
  activeToleranceMm?: number;
}
interface Option { disabled: boolean; setAttribute(name: string, value: string): void; removeAttribute(name: string): void }
interface FakeSelect { value: string; querySelector(selector: string): Option | null }
interface FakeLegend { hidden: boolean }
interface Controller {
  set(data: unknown): void;
  clear(): void;
  setAvailable(available: boolean): void;
  setTolerance(toleranceMm: number): void;
  renderLegend(): void;
}
interface Api { create(dependencies: Record<string, unknown>): Controller }

const context = {} as vm.Context & { Scan2CADViewerDeviationController?: Api };
context['globalThis'] = context;
vm.runInNewContext(readFileSync(path.resolve('web/dist/viewer-deviation-controller.js'), 'utf8'), context);
const api = context['Scan2CADViewerDeviationController']
  ?? (() => { throw new Error('Viewer deviation controller failed to load'); })();

function fixture() {
  let data: Heatmap | null = null;
  let draws = 0;
  let legendText = '';
  let rebinCalls = 0;
  const option: Option = {
    disabled: true,
    setAttribute() { option.disabled = true; },
    removeAttribute() { option.disabled = false; },
  };
  const select: FakeSelect = { value: 'scan', querySelector: () => option };
  const legend: FakeLegend = { hidden: true };
  const controller = api.create({
    modeSelect: select,
    legend,
    getHeatmap: () => data,
    setHeatmap: (next: Heatmap | null) => { data = next; },
    setSymmetryEnabled: () => undefined,
    localizedError: (render: () => string) => new Error(render()),
    translate: (key: string, values?: Record<string, string | number>) => `${key}:${values?.['p1'] ?? ''}:${values?.['p2'] ?? ''}:${values?.['p3'] ?? ''}`,
    bindText: (_element: FakeLegend | null, render: () => string) => { legendText = render(); },
    draw: () => { draws++; },
    rebin: (heatmap: Heatmap, tolerance: number) => {
      rebinCalls++;
      return { ...heatmap, activeToleranceMm: tolerance };
    },
  });
  return { controller, get data() { return data; }, option, select, legend, get draws() { return draws; },
    get legendText() { return legendText; }, get rebinCalls() { return rebinCalls; } };
}

const sample: Heatmap = {
  points: [[1, 2, 3]], groups: [[[1, 2, 3]], [], [], [], []], totalCount: 15, maxDeviationMm: 0.4,
};

test('validates deviation maps, activates their mode and renders localized legend', () => {
  const state = fixture();
  state.controller.set(sample);
  assert.equal(state.data, sample);
  assert.equal(state.select.value, 'deviation');
  assert.equal(state.option.disabled, false);
  assert.equal(state.legend.hidden, false);
  assert.match(state.legendText, /0\.400:1:15/);
  assert.equal(state.draws, 1);
});

test('rejects malformed or oversized deviation maps', () => {
  const state = fixture();
  assert.throws(() => state.controller.set(null), /viewer\.setDeviationHeatmap/);
  assert.throws(() => state.controller.set({ ...sample, points: Array.from({ length: 5001 }, () => [0, 0, 0]) }), /viewer\.setDeviationHeatmap/);
  assert.equal(state.data, null);
});

test('clears, toggles availability, and rebins only a loaded heatmap', () => {
  const state = fixture();
  state.controller.setTolerance(0.2);
  assert.equal(state.rebinCalls, 0);
  state.controller.set(sample);
  state.controller.setTolerance(0.2);
  assert.equal(state.rebinCalls, 1);
  assert.equal(state.data?.activeToleranceMm, 0.2);
  assert.match(state.legendText, /0\.200:1/);
  state.controller.clear();
  assert.equal(state.data, null);
  assert.equal(state.select.value, 'scan');
  assert.equal(state.option.disabled, true);
  assert.equal(state.legend.hidden, true);
  state.controller.setAvailable(true);
  assert.equal(state.option.disabled, false);
  assert.equal(state.draws, 4);
});

test('redraws deviation legend when user switches back to its mode', () => {
  const state = fixture();
  state.controller.set(sample);
  state.legend.hidden = true;
  state.select.value = 'scan';
  state.select.value = 'deviation';
  state.controller.renderLegend();
  assert.equal(state.legend.hidden, false);
  assert.match(state.legendText, /0\.400:1:15/);
});
