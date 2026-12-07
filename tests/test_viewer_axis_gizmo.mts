import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';

type Point3 = [number, number, number];
interface AxisGizmo { origin: Point3; direction: Point3; gizmo: 'line' | 'cross'; directions: [Point3, Point3] | null }
interface Controller { set(data: unknown, onMove: unknown): void; clear(): void; render(): void }
interface Api { create(dependencies: Record<string, unknown>): Controller }

const context = {} as vm.Context & { Scan2CADViewerAxisGizmo?: Api };
context['globalThis'] = context;
vm.runInNewContext(readFileSync(path.resolve('web/dist/viewer-axis-gizmo.js'), 'utf8'), context);
const api = context['Scan2CADViewerAxisGizmo']
  ?? (() => { throw new Error('Viewer axis gizmo failed to load'); })();
const normalize = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

function fixture(options: { interaction?: boolean; render?: boolean } = {}) {
  const attributes: [string, () => unknown][] = [];
  const handlers = new Map<string, (event: unknown) => void>();
  const captured: number[] = [];
  const classes = new Set<string>();
  const makeElement = () => {
    const values: Record<string, string> = {};
    const children: { values: Record<string, string> }[] = [];
    return {
      values, children,
      classList: { add: (value: string) => classes.add(value), remove: (value: string) => classes.delete(value) },
      setAttribute: (name: string, value: unknown) => { values[name] = String(value); },
      replaceChildren: () => { children.length = 0; },
      appendChild: (element: { values: Record<string, string> }) => { children.push(element); return element; },
    };
  };
  let cleared = 0;
  let drawn = 0;
  let layerVisible = true;
  let axis: AxisGizmo | null = null;
  const axisHandle = options.interaction || options.render ? {
    ...makeElement(),
    addEventListener: (type: string, handler: (event: Event) => void) => { handlers.set(type, handler as (event: unknown) => void); },
    setPointerCapture: (id: number) => { captured.push(id); },
  } as unknown as Element : null;
  const axisOverlay = options.interaction || options.render ? makeElement() : null;
  const axisSegments = makeElement();
  const controller = api.create({
    hasSymmetryHeatmap: () => true,
    clearSymmetryHeatmap: () => { cleared++; },
    setAxisGizmo: (value: AxisGizmo) => { axis = value; },
    getAxisGizmo: () => axis,
    setAxisOrigin: (origin: Point3) => { if (axis) axis.origin = origin; },
    getCamera: () => ({ extent: 10, yaw: 0, pitch: 0 }),
    getViewport: () => ({ width: 400, height: 200 }),
    projectDepth: (_origin: Point3) => 2,
    getLayerVisible: () => layerVisible,
    hasGeometry: () => true,
    getExtent: () => 10,
    buildSegments: () => [[[1, 2, 3], [4, 5, 6]]],
    projectToCanvas: (point: Point3, width: number, height: number) => [point[0] + width, point[1] + height],
    createSvgLine: makeElement,
    axisHandle,
    axisOverlay: axisOverlay as unknown as Element | null,
    axisSegments: axisSegments as unknown as Element,
    localizedError: (render: () => string) => new Error(render()),
    translate: (key: string) => key,
    bindAttribute: (_element: null, name: string, render: () => unknown) => { attributes.push([name, render]); },
    draw: () => { drawn++; },
  });
  return { controller, attributes, handlers, captured, classes, axisOverlay, axisSegments, setLayerVisible: (visible: boolean) => { layerVisible = visible; }, get axis() { return axis; }, get cleared() { return cleared; }, get drawn() { return drawn; } };
}

test('validates and copies the axis and binds accessible labels', () => {
  const state = fixture();
  const origin: Point3 = [1, 2, 3];
  const direction: Point3 = [0, 0, 1];
  const cross: [Point3, Point3] = [[1, 0, 0], [0, 1, 0]];
  state.controller.set({ origin, direction, gizmo: 'cross', directions: cross, label: 'Axis', description: 'Move axis' }, () => {});
  origin[0] = 9;
  cross[0][0] = 9;
  assert.deepEqual(normalize(state.axis), { origin: [1, 2, 3], direction: [0, 0, 1], gizmo: 'cross', directions: [[1, 0, 0], [0, 1, 0]] });
  assert.deepEqual(state.attributes.map(([name, render]) => [name, (render as () => unknown)()]), [['aria-label', 'Axis'], ['aria-label', 'Move axis']]);
  assert.equal(state.cleared, 1);
  assert.equal(state.drawn, 1);
});

test('resolves lazy axis labels whenever the accessible attributes refresh', () => {
  const state = fixture();
  let language = 'English';
  state.controller.set({
    origin: [0, 0, 0], direction: [0, 0, 1], gizmo: 'line',
    label: () => `${language} axis`, description: () => `${language} axis controls`,
  }, null);
  const [, label] = state.attributes[0] as [string, () => unknown];
  const [, description] = state.attributes[1] as [string, () => unknown];
  assert.equal(label(), 'English axis');
  assert.equal(description(), 'English axis controls');
  language = 'Česká';
  assert.equal(label(), 'Česká axis');
  assert.equal(description(), 'Česká axis controls');
});

test('rejects invalid axes and cross directions', () => {
  const state = fixture();
  assert.throws(() => state.controller.set({ origin: [0, 0], direction: [0, 0, 1], gizmo: 'line' }, null), /invalid\.symmetry\.axis/);
  assert.throws(() => state.controller.set({ origin: [0, 0, 0], direction: [0, 0, 1], gizmo: 'cross', directions: [[1, 0, 0]] }, null), /invalid\.cross\.directions/);
});

test('moves the axis with pointer capture and arrow-key adjustments', () => {
  const state = fixture({ interaction: true });
  let moved: Point3 | null = null;
  state.controller.set({ origin: [0, 0, 0], direction: [0, 0, 1], gizmo: 'line' }, (origin: Point3) => { moved = origin; });
  const fire = (type: string, event: unknown) => {
    const handler = state.handlers.get(type);
    assert.ok(handler, `missing ${type} listener`);
    handler(event);
  };
  let prevented = false;
  let stopped = false;
  fire('pointerdown', { pointerId: 7, clientX: 10, clientY: 10, preventDefault: () => { prevented = true; }, stopPropagation: () => { stopped = true; } });
  assert.deepEqual(state.captured, [7]);
  assert.equal(prevented, true);
  assert.equal(stopped, true);
  fire('pointermove', { pointerId: 8, clientX: 50, clientY: 50 });
  assert.deepEqual(normalize(state.axis?.origin), [0, 0, 0]);
  fire('pointermove', { pointerId: 7, clientX: 20, clientY: 15 });
  assert.deepEqual(normalize(state.axis?.origin), [0.25, -0.25, 0]);
  assert.deepEqual(normalize(moved), [0.25, -0.25, 0]);
  fire('pointerup', { pointerId: 7 });
  fire('pointermove', { pointerId: 7, clientX: 30, clientY: 20 });
  assert.deepEqual(normalize(state.axis?.origin), [0.25, -0.25, 0]);
  fire('keydown', { key: 'ArrowRight', preventDefault: () => { prevented = true; } });
  assert.deepEqual(normalize(state.axis?.origin), [0.375, -0.25, 0]);
  assert.equal(state.drawn, 3);
});

test('renders projected axis segments and hides the overlay when unavailable', () => {
  const state = fixture({ render: true });
  state.controller.set({ origin: [0, 0, 0], direction: [0, 0, 1], gizmo: 'line' }, null);
  state.controller.render();
  assert.equal((state.axisOverlay as unknown as { values: Record<string, string> }).values['viewBox'], '0 0 400 200');
  assert.equal(state.classes.has('is-visible'), true);
  assert.deepEqual((state.axisSegments as unknown as { children: { values: Record<string, string> }[] }).children[0]?.values,
    { x1: '401', y1: '202', x2: '404', y2: '205' });
  state.setLayerVisible(false);
  state.controller.render();
  assert.equal(state.classes.has('is-visible'), false);
});
