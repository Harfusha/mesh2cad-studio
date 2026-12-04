import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';

type Point3 = [number, number, number];
type PreparedPreview = {
  points: Point3[];
  bounds: { min: Point3; max: Point3; extents: Point3 };
  units: string;
  sourceKind: string;
  samplingResolution: number | null;
  frameId: string | null;
  totalSamples: number;
  representation: string | null;
  originWorkflow: string | null;
  badge: 'sampled' | 'original' | 'merged' | 'sampled-k';
  openBoundaryPoints: unknown[] | null;
};
type Api = { prepare(value: unknown): PreparedPreview };
interface Context extends vm.Context { Scan2CADViewerScanPreview?: Api }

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
      return value as Point3[];
    },
  },
});
vm.runInNewContext(readFileSync(path.resolve('web/dist/viewer-scan-preview.js'), 'utf8'), context);
const api = context['Scan2CADViewerScanPreview']
  ?? (() => { throw new Error('Viewer scan-preview data module failed to load'); })();

const validPreview = {
  status: 'PREVIEW_ONLY',
  display_points: [[0, 1, 2], [3, 4, 5]],
  bounds: { min: [0, 1, 2], max: [3, 4, 5], extents: [3, 3, 3] },
  units: 'mm',
  source_kind: 'MERGED_MULTISCAN',
  sampling_resolution_mm: 0.25,
  frame_id: 'PART_LOCAL',
  total_sampled_surface_points: 10,
  representation: 'SAMPLED_POINT_CLOUD',
  origin_workflow: 'MULTISCAN',
  open_boundary: { edge_count: 4, display_points: [[0, 1, 2], [3, 4, 5]] },
};

test('prepares scan preview with typed geometry, lineage, badge and open boundary', () => {
  const prepared = api.prepare(validPreview);
  assert.deepEqual(JSON.parse(JSON.stringify(prepared.points)), validPreview.display_points);
  assert.deepEqual(JSON.parse(JSON.stringify(prepared.bounds)), validPreview.bounds);
  assert.equal(prepared.units, 'mm');
  assert.equal(prepared.sourceKind, 'MERGED_MULTISCAN');
  assert.equal(prepared.samplingResolution, 0.25);
  assert.equal(prepared.frameId, 'PART_LOCAL');
  assert.equal(prepared.totalSamples, 10);
  assert.equal(prepared.badge, 'merged');
  assert.deepEqual(JSON.parse(JSON.stringify(prepared.openBoundaryPoints)), validPreview.open_boundary.display_points);
});

test('uses original and sampled badge precedence from preview metadata', () => {
  assert.equal(api.prepare({ ...validPreview, representation: 'RAW' }).badge, 'original');
  assert.equal(api.prepare({ ...validPreview, source_kind: 'OTHER', origin_workflow: 'SINGLE_SCAN', representation: 'SAMPLED_POINT_CLOUD' }).badge, 'sampled-k');
  assert.equal(api.prepare({ ...validPreview, source_kind: 'ORIGINAL_RAW', representation: 'MERGED_MULTISCAN' }).badge, 'original');
});

test('defaults the optional total sample count to submitted preview point count', () => {
  const previewWithoutTotal: Record<string, unknown> = { ...validPreview };
  delete previewWithoutTotal['total_sampled_surface_points'];
  previewWithoutTotal['source_kind'] = 'SCAN_POINT_CLOUD';
  previewWithoutTotal['origin_workflow'] = 'SINGLE_SCAN';
  const prepared = api.prepare(previewWithoutTotal);
  assert.equal(prepared.totalSamples, validPreview.display_points.length);
  assert.equal(prepared.badge, 'sampled');
});

test('rejects invalid points, bounds and sample counts with localized errors', () => {
  assert.throws(() => api.prepare({ ...validPreview, display_points: [[0, Infinity, 1]] }), /viewer\.setPreview\.invalid\.3d\.points/);
  assert.throws(() => api.prepare({ ...validPreview, bounds: { ...validPreview.bounds, min: [4, 1, 2] } }), /viewer\.setPreview\.invalid\.preview\.proposal/);
  assert.throws(() => api.prepare({ ...validPreview, total_sampled_surface_points: -1 }), /viewer\.setPreview\.invalid\.preview\.proposal/);
});
