import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';

type Point3 = [number, number, number];
interface Controller { set(data: unknown): void; show(mode: unknown): boolean; clear(): void; has(): boolean }
interface Api { create(dependencies: Record<string, unknown>): Controller }

const context = {} as vm.Context & { Scan2CADViewerFixtureComparison?: Api };
context['globalThis'] = context;
vm.runInNewContext(readFileSync(path.resolve('web/dist/viewer-fixture-comparison.js'), 'utf8'), context);
const api = context['Scan2CADViewerFixtureComparison']
  ?? (() => { throw new Error('Viewer fixture comparison failed to load'); })();
const normalize = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

function fixture() {
  let scan: Point3[] = [[1, 0, 0]];
  let overlay: Point3[] = [[2, 0, 0]];
  let uncertainty: Point3[] = [[3, 0, 0]];
  let status = '';
  let draws = 0;
  let uploads = 0;
  let selectionsCleared = 0;
  const controller = api.create({
    getScanPoints: () => scan,
    getProposalPoints: () => overlay,
    getUncertaintyPoints: () => uncertainty,
    setScanPoints: (value: Point3[]) => { scan = value; },
    setProposalPoints: (value: Point3[]) => { overlay = value; },
    setUncertaintyPoints: (value: Point3[]) => { uncertainty = value; },
    clearSelection: () => { selectionsCleared++; },
    uploadBuffers: () => { uploads++; },
    localizedError: (render: () => string) => new Error(render()),
    translate: (key: string, values?: Record<string, string | number>) => `${key}:${values?.['p1'] ?? ''}`,
    bindText: (_element: null, render: () => string) => { status = render(); },
    statusElement: null,
    draw: () => { draws++; },
  });
  return {
    controller,
    get scan() { return scan; }, get overlay() { return overlay; }, get uncertainty() { return uncertainty; },
    get status() { return status; }, get draws() { return draws; }, get uploads() { return uploads; },
    get selectionsCleared() { return selectionsCleared; },
  };
}

test('captures current scan and proposal, validates the future preview, then shows before and after', () => {
  const state = fixture();
  const before = [[1, 0, 0] as Point3];
  state.controller.set({
    display_points: [[4, 0, 0]], new_boundary_preview: [[5, 0, 0]], added_preview: [[6, 0, 0]],
  });
  assert.equal(state.controller.has(), true);
  state.controller.show('after');
  assert.deepEqual(normalize(state.scan), [[4, 0, 0]]);
  assert.deepEqual(normalize(state.overlay), [[6, 0, 0]]);
  assert.deepEqual(normalize(state.uncertainty), []);
  assert.match(state.status, /possible.result.scan/);
  state.controller.show('before');
  assert.deepEqual(normalize(state.scan), before);
  assert.deepEqual(normalize(state.overlay), [[2, 0, 0]]);
  assert.deepEqual(normalize(state.uncertainty), [[3, 0, 0]]);
  assert.match(state.status, /before.editing.scan/);
  assert.equal(state.draws, 2);
  assert.equal(state.uploads, 2);
  assert.equal(state.selectionsCleared, 2);
});

test('uses sampled boundary preview when comparison is not a mirror', () => {
  const state = fixture();
  state.controller.set({ display_points: [[4, 0, 0]], new_boundary_preview: [[5, 0, 0]] });
  state.controller.show('after');
  assert.deepEqual(normalize(state.overlay), [[5, 0, 0]]);
  assert.match(state.status, /possible.result.sampled.remaining.faces/);
});

test('rejects malformed or oversized previews and ignores unsupported modes', () => {
  const state = fixture();
  assert.throws(() => state.controller.set({ display_points: [], new_boundary_preview: [] }), /viewer\.setFixtureComparison/);
  assert.throws(() => state.controller.set({ display_points: [[NaN, 0, 0]], new_boundary_preview: [] }), /viewer\.setFixtureComparison/);
  assert.throws(() => state.controller.set({ display_points: Array.from({ length: 5001 }, () => [0, 0, 0]), new_boundary_preview: [] }), /viewer\.setFixtureComparison/);
  assert.equal(state.controller.show('sideways'), false);
  state.controller.clear();
  assert.equal(state.controller.has(), false);
  assert.equal(state.controller.show('before'), false);
});
