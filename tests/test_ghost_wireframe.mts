import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';

interface GhostWireframeApi { buildGhostWireframe(type: string, params: unknown): number[] }
const context = {} as vm.Context & { Scan2CADGhostWireframe?: GhostWireframeApi };
context['globalThis'] = context;
vm.runInNewContext(readFileSync(path.resolve('web/dist/ghost-wireframe.js'), 'utf8'), context);
const ghost = context['Scan2CADGhostWireframe'];
assert.ok(ghost);
const normalize = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

test('preserves finite line segments and falls back to alternate line input', () => {
  const segments = [0, 1, 2, 3, 4, 5];
  assert.equal(ghost.buildGhostWireframe('lines', { segments }), segments);
  assert.deepEqual(normalize(ghost.buildGhostWireframe('LINES', { segments: [NaN], lines: segments })), segments);
  assert.deepEqual(normalize(ghost.buildGhostWireframe('lines', { segments: [NaN], lines: ['0', 1] })), []);
});

test('builds a twelve-edge box with requested dimensions', () => {
  const lines = ghost.buildGhostWireframe('box', { length: 10, width: 20, height: 30 });
  assert.equal(lines.length, 72);
  assert.deepEqual(normalize(lines.slice(0, 6)), [-5, -10, -15, 5, -10, -15]);
});

test('builds finite cylinder and sleeve wireframes with stable segment counts', () => {
  const cylinder = ghost.buildGhostWireframe('cylinder', { radius: 5, height: 12 });
  const sleeve = ghost.buildGhostWireframe('sleeve', { outer_radius: 5, bore_radius: 2, height: 12 });
  assert.equal(cylinder.length, 312);
  assert.equal(sleeve.length, 624);
  assert.ok(cylinder.every(Number.isFinite));
  assert.ok(sleeve.every(Number.isFinite));
});

test('uses defaults and ignores unsupported geometry types', () => {
  assert.equal(ghost.buildGhostWireframe('cylinder', {}).length, 312);
  assert.deepEqual(normalize(ghost.buildGhostWireframe('cone', { radius: 3 })), []);
  assert.deepEqual(normalize(ghost.buildGhostWireframe('sleeve', { radius: Infinity, height: NaN })),
    normalize(ghost.buildGhostWireframe('sleeve', {})));
});
