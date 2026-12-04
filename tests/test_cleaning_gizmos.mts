import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';

type Point3 = [number, number, number];
const rounded = (point: Point3 | undefined): number[] | undefined => point?.map(value => Number(value.toFixed(12)));
type GizmoSpec = { origin: Point3; direction: Point3; gizmo: string; directions?: Point3[]; label?: () => string; description?: () => string };
type AxisEdit = { base: Point3 | null; direction: Point3 | null; normals: Point3[] | null; mode: string; translation: Point3; rotation: Point3; gizmo: string };
type Dependencies = {
  translate(key: string): string;
  formatVector(vector: Point3): string;
  getManualCut(): { active: boolean; fields: string[] };
  clearAxisGizmo(): void;
  setAxisGizmo(spec: GizmoSpec, onMove: (origin: Point3) => void): void;
  setManualCutOrigin(values: [string, string, string]): void;
  markManualChanged(): void;
  updateManual(): void;
  getAxisEdit(): AxisEdit;
  rotateVector(vector: Point3, angles: Point3): Point3;
  setAxisTranslation(values: [string, string, string]): void;
  markAxisChanged(): void;
  bindAxisCenter(message: () => string): void;
};
type Controller = { updateManual(): void; updateAxis(): void };
type Api = { create(dependencies: Dependencies): Controller };
interface Context extends vm.Context { Scan2CADCleaningGizmos?: Api }

const context = {} as Context;
context['globalThis'] = context;
vm.runInNewContext(readFileSync(path.resolve('web/dist/cleaning-gizmos.js'), 'utf8'), context);
const api = context['Scan2CADCleaningGizmos']
  ?? (() => { throw new Error('Cleaning gizmo module failed to load'); })();

function fixture() {
  const manual = { active: true, fields: ['0', '0', '0', '0', '0', '2'] };
  const axis: AxisEdit = {
    base: [1, 2, 3], direction: [1, 0, 0], normals: [[0, 1, 0], [0, 0, 1]],
    mode: 'MIRROR_CROSS', translation: [0.5, -1, 2], rotation: [0, 0, 90], gizmo: 'line',
  };
  const state = {
    spec: null as GizmoSpec | null, onMove: null as ((origin: Point3) => void) | null,
    clearCount: 0, manualOrigin: null as [string, string, string] | null, manualChanged: 0,
    axisTranslation: null as [string, string, string] | null, axisChanged: 0, centerMessage: '',
  };
  const controller = api.create({
    translate: (key: string, values?: Record<string, number | string>) => values ? `${key} ${JSON.stringify(values)}` : key,
    formatVector: (vector: Point3) => vector.join(', '),
    getManualCut: () => manual,
    clearAxisGizmo: () => { state.clearCount++; },
    setAxisGizmo: (spec: GizmoSpec, onMove: (origin: Point3) => void) => { state.spec = spec; state.onMove = onMove; },
    setManualCutOrigin: (values: [string, string, string]) => { state.manualOrigin = values; },
    markManualChanged: () => { state.manualChanged++; },
    updateManual: () => {},
    getAxisEdit: () => axis,
    rotateVector: (vector: Point3, angles: Point3) => {
      const radians = angles[2] * Math.PI / 180;
      return [Math.cos(radians) * vector[0] - Math.sin(radians) * vector[1], Math.sin(radians) * vector[0] + Math.cos(radians) * vector[1], vector[2]];
    },
    setAxisTranslation: (values: [string, string, string]) => { state.axisTranslation = values; },
    markAxisChanged: () => { state.axisChanged++; },
    bindAxisCenter: (message: () => string) => { state.centerMessage = message(); },
  });
  return { manual, axis, state, controller };
}

test('validates manual cut plane and projects drag onto its normal', () => {
  const { manual, state, controller } = fixture();
  manual.fields[4] = '';
  controller.updateManual();
  assert.equal(state.clearCount, 1);
  manual.fields[4] = '2';
  controller.updateManual();
  assert.deepEqual(JSON.parse(JSON.stringify(state.spec?.origin)), [0, 0, 0]);
  assert.equal(state.spec?.gizmo, 'cross');
  assert.equal(state.spec?.label?.(), 'app.updateManualCutGizmo.drag.the.removal.boundary');
  state.onMove?.([0, 0, 2]);
  assert.deepEqual(JSON.parse(JSON.stringify(state.manualOrigin)), ['0.0000', '1.0000', '1.0000']);
  assert.equal(state.manualChanged, 1);
});

test('rotates translated cross axes and updates translation after drag', () => {
  const { state, controller } = fixture();
  controller.updateAxis();
  assert.deepEqual(JSON.parse(JSON.stringify(state.spec?.origin)), [1.5, 1, 5]);
  assert.deepEqual(rounded(state.spec?.direction), [0, 1, 0]);
  assert.deepEqual(state.spec?.directions?.map(rounded), [[-1, 0, 0], [0, 0, 1]]);
  state.onMove?.([2, 3, 4]);
  assert.deepEqual(state.axisTranslation, ['1.0000', '1.0000', '1.0000']);
  assert.equal(state.axisChanged, 1);
  assert.match(state.centerMessage, /2, 3, 4/);
});

test('clears malformed manual plane and leaves incomplete cross selection unchanged', () => {
  const { manual, axis, state, controller } = fixture();
  manual.fields = ['0', '0', '0', '0', '0', '0'];
  controller.updateManual();
  assert.equal(state.clearCount, 1);
  axis.normals = null;
  const before = state.spec;
  controller.updateAxis();
  assert.equal(state.spec, before);
});

test('loads strict gizmo controller before app and removes manual and axis calculations from JavaScript', () => {
  const html = readFileSync(path.resolve('web/index.html'), 'utf8');
  const moduleIndex = html.indexOf('dist/cleaning-gizmos.js');
  const appIndex = html.indexOf('/studio/app.js');
  assert.ok(moduleIndex >= 0 && appIndex > moduleIndex);
  const app = readFileSync(path.resolve('web/app.js'), 'utf8');
  assert.match(app, /function updateManualCutGizmo\(\)\{\s*cleaningGizmoController\.updateManual\(\);\s*\}/);
  assert.match(app, /function updateAxisGizmoPreview\(\)\{\s*cleaningGizmoController\.updateAxis\(\);\s*\}/);
});
