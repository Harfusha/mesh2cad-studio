import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';

type Point3 = [number, number, number];
interface Result {
  mode: 'MIRROR_PLANE' | 'MIRROR_CROSS' | 'ROTATIONAL_AXIS';
  deviationMm: (number | null)[];
  measuredCount: number;
  unknownCount: number;
  legend: { unit: 'mm'; minMm: number | null; maxMm: number | null };
}
interface Option { disabled: boolean; setAttribute(name: string, value: string): void; removeAttribute(name: string): void }
interface FakeSelect { value: string; querySelector(selector: string): Option | null }
interface FakeLegend { hidden: boolean }
interface Heatmap { groups: Point3[][]; result: Result }
interface Controller { set(options: unknown): void; clear(): void }
interface Api { create(dependencies: Record<string, unknown>): Controller }

const context = {} as vm.Context & { Scan2CADViewerSymmetryController?: Api };
context['globalThis'] = context;
vm.runInNewContext(readFileSync(path.resolve('web/dist/viewer-symmetry-controller.js'), 'utf8'), context);
const api = context['Scan2CADViewerSymmetryController']
  ?? (() => { throw new Error('Viewer symmetry controller failed to load'); })();
const normalize = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

function fixture() {
  const points: Point3[] = [[0, 0, 0], [1, 0, 0], [2, 0, 0], [3, 0, 0], [4, 0, 0], [5, 0, 0]];
  const result: Result = {
    mode: 'MIRROR_PLANE', deviationMm: [0, 0.2, 0.4, 0.6, 0.8, null], measuredCount: 5, unknownCount: 1,
    legend: { unit: 'mm', minMm: 0, maxMm: 0.8 },
  };
  const option: Option = {
    disabled: true,
    setAttribute() { option.disabled = true; },
    removeAttribute() { option.disabled = false; },
  };
  const select: FakeSelect = { value: 'scan', querySelector: () => option };
  const legend: FakeLegend = { hidden: true };
  let units = 'mm';
  let resolution = 0.1;
  let heatmap: Heatmap | null = null;
  let enabled = false;
  let draws = 0;
  let legendText = '';
  let buildOptions: Record<string, unknown> | null = null;
  const controller = api.create({
    modeSelect: select, legend,
    getPoints: () => points,
    getUnits: () => units,
    getSamplingResolution: () => resolution,
    setHeatmap: (value: Heatmap | null) => { heatmap = value; },
    setEnabled: (value: boolean) => { enabled = value; },
    build: (_scanPoints: unknown, options: unknown) => { buildOptions = options as Record<string, unknown>; return result; },
    localizedError: (render: () => string) => new Error(render()),
    translate: (key: string, values?: Record<string, string | number>) => `${key}:${values?.['p1'] ?? ''}:${values?.['p2'] ?? ''}:${values?.['p3'] ?? ''}:${values?.['p4'] ?? ''}`,
    bindText: (_element: FakeLegend | null, render: () => string) => { legendText = render(); },
    draw: () => { draws++; },
  });
  return {
    controller, points, result, option, select, legend,
    get heatmap() { return heatmap; }, get enabled() { return enabled; }, get draws() { return draws; },
    get legendText() { return legendText; }, get buildOptions() { return buildOptions; },
    set units(value: string) { units = value; }, set resolution(value: number) { resolution = value; },
  };
}

test('requires confirmed millimetres and positive sampling resolution', () => {
  const state = fixture();
  state.units = 'source_units';
  assert.throws(() => state.controller.set({ mode: 'MIRROR_PLANE' }), /viewer\.setSymmetryHeatmap/);
  state.units = 'mm';
  state.resolution = 0;
  assert.throws(() => state.controller.set({ mode: 'MIRROR_PLANE' }), /viewer\.setSymmetryHeatmap/);
  assert.equal(state.heatmap, null);
});

test('groups measured deviations and unknown points, then renders the localized legend', () => {
  const state = fixture();
  state.controller.set({ mode: 'MIRROR_PLANE', scaleMmPerUnit: 99, samplingResolutionMm: 99 });
  assert.deepEqual(normalize(state.heatmap?.groups.map(group => group.length)), [1, 1, 1, 1, 1, 1]);
  assert.deepEqual(normalize(state.heatmap?.groups[5]), [state.points[5]]);
  assert.equal(state.enabled, true);
  assert.equal(state.select.value, 'symmetry');
  assert.equal(state.option.disabled, false);
  assert.equal(state.legend.hidden, false);
  assert.match(state.legendText, /0\.000:0\.800:5:1/);
  assert.deepEqual(normalize(state.buildOptions), { mode: 'MIRROR_PLANE', scaleMmPerUnit: 1, samplingResolutionMm: 0.1 });
  assert.equal(state.draws, 1);
});

test('clears symmetry state, selector and legend', () => {
  const state = fixture();
  state.controller.set({ mode: 'MIRROR_PLANE' });
  state.controller.clear();
  assert.equal(state.heatmap, null);
  assert.equal(state.enabled, false);
  assert.equal(state.select.value, 'scan');
  assert.equal(state.option.disabled, true);
  assert.equal(state.legend.hidden, true);
  assert.equal(state.legendText, '');
  assert.equal(state.draws, 2);
});
