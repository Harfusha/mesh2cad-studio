import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';

type Point3 = [number, number, number];
type Triangle = [number, number, number];
type FaceBinding = { feature_id: string; parameter_key: string; label: string } | null;
type PreparedCadPreview = {
  hasMesh: boolean;
  points: Point3[];
  vertices: Point3[];
  faces: Triangle[];
  triangles: [Point3, Point3, Point3][];
  faceBindings: FaceBinding[];
  units: string;
  frameId: string | null;
  sourceKind: string;
  samplingResolution: number | null;
  bounds: { min: Point3; max: Point3 } | null;
};
type Api = { prepare(value: unknown): PreparedCadPreview };
interface Context extends vm.Context { Scan2CADViewerCadPreview?: Api }

const context = {} as Context;
context['globalThis'] = context;
Object.assign(context, {
  Scan2CADI18n: {
    t: (key: string) => key,
    localizedError: (message: () => string) => new Error(message()),
  },
  Scan2CADViewerPicking: {
    validatePointCloud(value: unknown, maximum: number): Point3[] {
      if (!Array.isArray(value) || value.length > maximum || !value.every(point =>
        Array.isArray(point) && point.length === 3 && point.every(Number.isFinite))) {
        throw new TypeError('Invalid point cloud');
      }
      return value.map(point => [...point]) as Point3[];
    },
  },
});
vm.runInNewContext(readFileSync(path.resolve('web/dist/viewer-cad-preview.js'), 'utf8'), context);
const api = context['Scan2CADViewerCadPreview']
  ?? (() => { throw new Error('Viewer CAD-preview data module failed to load'); })();

test('normalizes surface geometry, derived triangles, feature bindings and lineage', () => {
  const prepared = api.prepare({
    status: 'PREVIEW_ONLY', units: 'mm', frame_id: 'PART_LOCAL', source_kind: 'CAD_CANDIDATE',
    sampling_resolution_mm_estimate: 0.25, sampling_resolution_mm: 0.5,
    display_vertices: [[0, 0, 0], [1, 0, 0], [0, 1, 0]], display_faces: [[0, 1, 2]],
    display_face_bindings: [{ feature_id: 'hole', parameter_key: 'diameter' }],
    bounds: { min: [0, 0, 0], max: [1, 1, 0] },
  });
  assert.equal(prepared.hasMesh, true);
  assert.deepEqual(JSON.parse(JSON.stringify(prepared.points)), [[0, 0, 0], [1, 0, 0], [0, 1, 0]]);
  assert.deepEqual(JSON.parse(JSON.stringify(prepared.faces)), [[0, 1, 2]]);
  assert.deepEqual(JSON.parse(JSON.stringify(prepared.triangles)), [[[0, 0, 0], [1, 0, 0], [0, 1, 0]]]);
  assert.deepEqual(JSON.parse(JSON.stringify(prepared.faceBindings)), [{ feature_id: 'hole', parameter_key: 'diameter', label: 'hole' }]);
  assert.equal(prepared.samplingResolution, 0.25);
  assert.equal(prepared.frameId, 'PART_LOCAL');
  assert.deepEqual(JSON.parse(JSON.stringify(prepared.bounds)), { min: [0, 0, 0], max: [1, 1, 0] });
});

test('keeps point-only previews and ignores a binding array with mismatched length', () => {
  const prepared = api.prepare({
    status: 'PREVIEW_ONLY', display_points: [[2, 3, 4]], units: 'source_units',
    display_vertices: [[0, 0, 0], [1, 0, 0], [0, 1, 0]], display_faces: [[0, 1, 2]],
    display_face_bindings: [],
  });
  assert.deepEqual(JSON.parse(JSON.stringify(prepared.points)), [[2, 3, 4]]);
  assert.deepEqual(JSON.parse(JSON.stringify(prepared.faceBindings)), []);
  assert.equal(prepared.samplingResolution, null);
  assert.equal(prepared.frameId, null);
  assert.equal(prepared.sourceKind, 'CAD_PREVIEW');
});

test('rejects invalid surface vertices, triangle indices, bindings and bounds', () => {
  const base = {
    status: 'PREVIEW_ONLY', units: 'mm',
    display_vertices: [[0, 0, 0], [1, 0, 0], [0, 1, 0]], display_faces: [[0, 1, 2]],
  };
  assert.throws(() => api.prepare({ ...base, display_vertices: [[0, Infinity, 0], [1, 0, 0], [0, 1, 0]] }), /viewer\.setCadPreview\.invalid\.cad\.surface\.vertices/);
  assert.throws(() => api.prepare({ ...base, display_faces: [[0, 1, 9]] }), /viewer\.setCadPreview\.invalid\.cad\.surface\.triangles/);
  assert.throws(() => api.prepare({ ...base, display_face_bindings: [{ feature_id: 'x' }] }), /viewer\.setCadPreview\.invalid\.cad\.face\.bindings/);
  assert.throws(() => api.prepare({ ...base, bounds: { min: [1, 0, 0], max: [0, 1, 1] } }), /viewer\.setCadPreview\.invalid\.cad\.preview/);
});
