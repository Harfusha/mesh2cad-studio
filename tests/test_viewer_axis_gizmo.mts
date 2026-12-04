import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';

type Point3 = [number, number, number];
interface AxisGizmo { origin: Point3; direction: Point3; gizmo: 'line' | 'cross'; directions: [Point3, Point3] | null }
interface Controller { set(data: unknown, onMove: unknown): void }
interface Api { create(dependencies: Record<string, unknown>): Controller }

const context = {} as vm.Context & { Scan2CADViewerAxisGizmo?: Api };
context['globalThis'] = context;
vm.runInNewContext(readFileSync(path.resolve('web/dist/viewer-axis-gizmo.js'), 'utf8'), context);
const api = context['Scan2CADViewerAxisGizmo']
  ?? (() => { throw new Error('Viewer axis gizmo failed to load'); })();
const normalize = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

function fixture() {
  const attributes: unknown[] = [];
  let cleared = 0;
  let drawn = 0;
  let axis: AxisGizmo | null = null;
  let move: ((origin: Point3[]) => void) | null = null;
  const controller = api.create({
    hasSymmetryHeatmap: () => true,
    clearSymmetryHeatmap: () => { cleared++; },
    setAxisGizmo: (value: AxisGizmo, callback: ((origin: Point3[]) => void) | null) => { axis = value; move = callback; },
    axisHandle: null,
    axisOverlay: null,
    localizedError: (render: () => string) => new Error(render()),
    translate: (key: string) => key,
    bindAttribute: (_element: null, name: string, render: () => unknown) => { attributes.push([name, render()]); },
    draw: () => { drawn++; },
  });
  return { controller, attributes, get axis() { return axis; }, get move() { return move; }, get cleared() { return cleared; }, get drawn() { return drawn; } };
}

test('validates and copies the axis, binds accessible labels and preserves a move callback', () => {
  const state = fixture();
  const origin: Point3 = [1, 2, 3];
  const direction: Point3 = [0, 0, 1];
  const cross: [Point3, Point3] = [[1, 0, 0], [0, 1, 0]];
  let moved: Point3[] | null = null;
  state.controller.set({ origin, direction, gizmo: 'cross', directions: cross, label: 'Axis', description: 'Move axis' }, (value: Point3[]) => { moved = value; });
  origin[0] = 9;
  cross[0][0] = 9;
  assert.deepEqual(normalize(state.axis), { origin: [1, 2, 3], direction: [0, 0, 1], gizmo: 'cross', directions: [[1, 0, 0], [0, 1, 0]] });
  assert.deepEqual(state.attributes, [['aria-label', 'Axis'], ['aria-label', 'Move axis']]);
  state.move?.([[4, 5, 6]]);
  assert.deepEqual(moved, [[4, 5, 6]]);
  assert.equal(state.cleared, 1);
  assert.equal(state.drawn, 1);
});

test('rejects invalid axes and cross directions, and ignores non-function move callbacks', () => {
  const state = fixture();
  assert.throws(() => state.controller.set({ origin: [0, 0], direction: [0, 0, 1], gizmo: 'line' }, null), /invalid\.symmetry\.axis/);
  assert.throws(() => state.controller.set({ origin: [0, 0, 0], direction: [0, 0, 1], gizmo: 'cross', directions: [[1, 0, 0]] }, null), /invalid\.cross\.directions/);
  state.controller.set({ origin: [0, 0, 0], direction: [0, 0, 1], gizmo: 'line' }, 'not a callback');
  assert.equal(state.move, null);
});
