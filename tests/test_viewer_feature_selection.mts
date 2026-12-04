import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';

type Point3 = [number, number, number];
type Triangle = [Point3, Point3, Point3];
type Binding = { feature_id: string } | null;
type SelectionData = {
  points: Point3[];
  triangles: Triangle[];
  bindings: Binding[];
  scanFrameId: string | null;
  cadFrameId: string | null;
  scanUnits: string;
  cadUnits: string;
  scanSamplingResolution: number | null;
  cadSamplingResolution: number | null;
};
type Controller = { select(featureId: unknown): boolean };
type Api = { create(dependencies: Record<string, unknown>): Controller };
interface Context extends vm.Context { Scan2CADViewerFeatureSelection?: Api }

const context = {} as Context;
context['globalThis'] = context;
vm.runInNewContext(readFileSync(path.resolve('web/dist/viewer-feature-selection.js'), 'utf8'), context);
const api = context['Scan2CADViewerFeatureSelection']
  ?? (() => { throw new Error('Viewer feature-selection module failed to load'); })();

function fixture() {
  const data: SelectionData = {
    points: [[1.59, 0, 0], [1.61, 0, 0], [-0.59, 0, 0], [-0.61, 0, 0], [10.5, 0, 0]],
    triangles: [
      [[0, 0, 0], [1, 0, 0], [0, 1, 0]],
      [[10, 0, 0], [11, 0, 0], [10, 1, 0]],
    ],
    bindings: [{ feature_id: 'A' }, { feature_id: 'B' }],
    scanFrameId: 'PART_LOCAL', cadFrameId: 'PART_LOCAL', scanUnits: 'mm', cadUnits: 'mm',
    scanSamplingResolution: 0.1, cadSamplingResolution: 0.2,
  };
  const state = { selected: '', featurePoints: [] as Point3[], draws: 0, calls: [] as { candidates: Point3[]; tolerance: number; featureId: string }[] };
  const controller = api.create({
    getData: () => data,
    setSelection: (featureId: string) => { state.selected = featureId; },
    setFeatureScanPoints: (points: Point3[]) => { state.featurePoints = points; },
    pickFeaturePoints: (candidates: Point3[], tolerance: number, featureId: string) => {
      state.calls.push({ candidates, tolerance, featureId });
      return candidates;
    },
    draw: () => { state.draws++; },
  });
  return { data, state, controller };
}

test('selects only same-feature scan points within resolution-based geometry bounds', () => {
  const { state, controller } = fixture();
  assert.equal(controller.select('A'), true);
  assert.equal(state.selected, 'A');
  assert.equal(state.draws, 1);
  assert.equal(state.calls.length, 1);
  assert.ok(Math.abs((state.calls[0]?.tolerance ?? 0) - 0.6) < 1e-12);
  assert.deepEqual(JSON.parse(JSON.stringify(state.calls[0]?.candidates)), [[1.59, 0, 0], [-0.59, 0, 0]]);
  assert.deepEqual(JSON.parse(JSON.stringify(state.featurePoints)), [[1.59, 0, 0], [-0.59, 0, 0]]);
});

test('rejects unknown feature without state change and skips incompatible registration', () => {
  const state = fixture();
  assert.equal(state.controller.select('missing'), false);
  assert.equal(state.state.draws, 0);
  state.data.cadFrameId = 'OTHER_FRAME';
  assert.equal(state.controller.select('A'), true);
  assert.equal(state.state.selected, 'A');
  assert.equal(state.state.calls.length, 0);
  assert.equal(state.state.draws, 1);
  assert.deepEqual(JSON.parse(JSON.stringify(state.state.featurePoints)), []);

  const wrongUnits = fixture();
  wrongUnits.data.cadUnits = 'source_units';
  assert.equal(wrongUnits.controller.select('A'), true);
  assert.equal(wrongUnits.state.calls.length, 0);

  const invalidResolution = fixture();
  invalidResolution.data.scanSamplingResolution = 0;
  assert.equal(invalidResolution.controller.select('A'), true);
  assert.equal(invalidResolution.state.calls.length, 0);
});
