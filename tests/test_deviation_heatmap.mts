import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { runInNewContext } from 'node:vm';

function ply(rows: string[], count = rows.length): Uint8Array {
  return new TextEncoder().encode(`ply\nformat ascii 1.0\nelement vertex ${count}\nproperty float x\nproperty float y\nproperty float z\nproperty uchar red\nproperty uchar green\nproperty uchar blue\nend_header\n${rows.join('\n')}\n`);
}

test('reads bounded colored points and reports known millimeter scale', () => {
  const result = api().parseDeviationPly(ply(['1 2 3 0 0 127', '-1 0 4 255 0 0']));
  assert.deepEqual(JSON.parse(JSON.stringify(result.points)), [[1, 2, 3], [-1, 0, 4]]);
  assert.equal(result.maxDeviationMm, 0.2);
  assert.equal(result.totalCount, 2);
});

test('rejects unsupported, malformed, and oversized artifacts', () => {
  assert.throws(() => api().parseDeviationPly(new TextEncoder().encode('ply\nformat binary_little_endian 1.0\n')), /FORMAT/);
  assert.throws(() => api().parseDeviationPly(ply(['NaN 0 0 0 0 0'])), /VERTEX/);
  assert.throws(() => api().parseDeviationPly(new Uint8Array(100_000_001)), /SIZE/);
});

test('samples large point sets to the viewer cap', () => {
  const rows = Array.from({ length: 6000 }, (_, index) => `${index} 0 0 0 0 127`);
  const result = api().parseDeviationPly(ply(rows));
  assert.equal(result.points.length, 5000);
  assert.equal(result.totalCount, 6000);
});

test('rebins measured colors using the selected tolerance', () => {
  const result = api().rebinDeviation(api().parseDeviationPly(ply(['1 2 3 0 0 127', '4 5 6 255 0 0'])), 0.05);
  assert.ok(result);
  assert.equal(result.activeToleranceMm, 0.05);
  assert.equal(result.groups[0]?.length, 1);
  assert.equal(result.groups[4]?.length, 1);
});

test('packs valid groups into contiguous Float32 triples with exact parity', () => {
  const points = [[1, -2, 3], [4.5, 0, -6]];
  assert.deepEqual(Array.from(api().packHeatmapPoints(points)), Array.from(new Float32Array(points.flat())));
});

test('falls back to flat packing for sparse or malformed point groups', () => {
  const fixtures: unknown[] = [[[4, , 6]], [[], [1, 2, 3]], []];
  for (const fixture of fixtures) {
    assert.deepEqual(Array.from(api().packHeatmapPoints(fixture)),
      Array.from(new Float32Array((fixture as number[][]).flat())));
  }
});

test('compiled browser script preserves bounded sampling', () => {
  const result = api().parseDeviationPly(ply(['1 2 3 0 0 127', '4 5 6 255 0 0']));
  assert.equal(result.points.length, 2);
  assert.equal(result.totalCount, 2);
});

function api(): NonNullable<Window['Scan2CADDeviationHeatmap']> {
  const script = readFileSync(new URL('../web/dist/deviation-heatmap.js', import.meta.url), 'utf8');
  const sandbox = { window: {} as Window, TextDecoder, Uint8Array };
  runInNewContext(script, sandbox);
  if (!sandbox.window.Scan2CADDeviationHeatmap) throw new Error('compiled heatmap API missing');
  return sandbox.window.Scan2CADDeviationHeatmap;
}
