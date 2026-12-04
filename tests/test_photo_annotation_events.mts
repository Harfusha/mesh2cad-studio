import assert from 'node:assert/strict';
import test from 'node:test';
import {
  bindPhotoAnnotationEvents,
  type PhotoAnnotationEventsInput,
} from '../web/app/photo-annotation-events.mts';

class ControlMock {
  value = '';
  hidden = false;
  disabled = false;
  dataset: Record<string, string> = {};
  options: unknown[] = [{}, {}];
  onclick: (() => void) | null = null;
  onchange: ((event: Event) => void) | null = null;
  private listeners = new Map<string, (event: Event) => void>();
  addEventListener(name: string, listener: (event: Event) => void): void { this.listeners.set(name, listener); }
  dispatch(name: string, event: Event): void { this.listeners.get(name)?.(event); }
  getBoundingClientRect(): DOMRect { return { left: 10, top: 20, width: 200, height: 100 } as DOMRect; }
}

function harness() {
  const controls = {
    canvas: new ControlMock(), inputMode: new ControlMock(),
    cancelPoint: new ControlMock(), correspondenceControls: new ControlMock(),
    asset: new ControlMock(), coordinates: { x: new ControlMock(), y: new ControlMock(), z: new ControlMock() },
    pointStatus: new ControlMock(), pickPoint: new ControlMock(), undo: new ControlMock(), clear: new ControlMock(),
    save: new ControlMock(), estimate: new ControlMock(), confirm: new ControlMock(), project: new ControlMock(),
  };
  const state = { image: {} as HTMLImageElement, points: [] as [number, number][], correspondences: [] as Array<{
    image_point: [number, number]; scan_point_mm: [number, number, number];
  }> };
  const statuses: string[] = [];
  const texts: string[] = [];
  const attributes: Array<[string, string]> = [];
  const drawn: number[] = [];
  const pointCallbacks: Array<(point: unknown) => boolean> = [];
  let selectedAssetId: string | null = 'asset-1';
  let pointPicked = false;
  let cancelCount = 0;
  const input: PhotoAnnotationEventsInput = {
    controls: {
      canvas: controls.canvas as unknown as HTMLCanvasElement,
      inputMode: controls.inputMode as unknown as HTMLSelectElement,
      cancelPoint: controls.cancelPoint as unknown as HTMLButtonElement,
      correspondenceControls: controls.correspondenceControls as unknown as HTMLElement,
      asset: controls.asset as unknown as HTMLSelectElement,
      coordinates: Object.fromEntries(Object.entries(controls.coordinates).map(([axis, field]) => [axis, field as unknown as HTMLInputElement])) as unknown as PhotoAnnotationEventsInput['controls']['coordinates'],
      pointStatus: controls.pointStatus as unknown as HTMLElement,
      pickPoint: controls.pickPoint as unknown as HTMLButtonElement,
      undo: controls.undo as unknown as HTMLButtonElement,
      clear: controls.clear as unknown as HTMLButtonElement,
      save: controls.save as unknown as HTMLButtonElement,
      estimate: controls.estimate as unknown as HTMLButtonElement,
      confirm: controls.confirm as unknown as HTMLButtonElement,
      project: controls.project as unknown as HTMLButtonElement,
    },
    state,
    currentAssetId: () => selectedAssetId,
    pointPicked: { get: () => pointPicked, set: value => { pointPicked = value; } },
    viewer: {
      cancelPointSelection: () => { cancelCount += 1; },
      startPointSelection: callback => { pointCallbacks.push(callback); return true; },
    },
    draw: () => { drawn.push(state.points.length + state.correspondences.length); },
    setStatus: message => { statuses.push(message); },
    bindText: (element, render) => { if (element) texts.push(render()); },
    bindAttribute: (_element, name, render) => { attributes.push([name, render()]); },
    translate: (key, params = {}) => `${key}:${params['p1'] ?? ''}`,
    save: () => {}, estimate: () => {}, confirm: () => {}, project: () => {},
  };
  return {
    bind: () => bindPhotoAnnotationEvents(input), controls, state, statuses, texts, attributes, drawn,
    pointCallbacks, setSelectedAssetId: (value: string | null) => { selectedAssetId = value; },
    isPointPicked: () => pointPicked, cancelCount: () => cancelCount,
  };
}

test('adds normalized outline points and wires handlers once', () => {
  const subject = harness();
  subject.bind(); subject.bind();
  const canvas = subject.controls.canvas as unknown as ControlMock;
  assert.equal(canvas.dataset['bound'], 'true');
  assert.equal(subject.pointCallbacks.length, 0);
  canvas.dispatch('click', { clientX: 110, clientY: 70 } as MouseEvent);
  assert.deepEqual(subject.state.points, [[0.5, 0.5]]);
  assert.deepEqual(subject.drawn, [1]);
  assert.match(subject.statuses[0] ?? '', /outline.points/);
});

test('requires a calibrated asset and finite coordinates before adding correspondences', () => {
  const subject = harness();
  subject.bind();
  const canvas = subject.controls.canvas as unknown as ControlMock;
  const inputMode = subject.controls.inputMode as unknown as ControlMock;
  const asset = subject.controls.asset as unknown as ControlMock;
  inputMode.value = 'correspondence';
  asset.value = '';
  canvas.dispatch('click', { clientX: 50, clientY: 50 } as MouseEvent);
  assert.equal(subject.state.correspondences.length, 0);
  assert.match(subject.statuses.at(-1) ?? '', /choose.a.calibrated.scan.first/);

  asset.value = 'asset-1';
  canvas.dispatch('click', { clientX: 50, clientY: 50 } as MouseEvent);
  assert.equal(subject.state.correspondences.length, 0);
  assert.match(subject.statuses.at(-1) ?? '', /enter.valid.x.y.and.z/);
});

test('adds unique scan correspondences and clears picked coordinates', () => {
  const subject = harness();
  subject.bind();
  const canvas = subject.controls.canvas as unknown as ControlMock;
  (subject.controls.inputMode as unknown as ControlMock).value = 'correspondence';
  for (const [axis, value] of Object.entries({ x: '1', y: '2', z: '3' })) {
    (subject.controls.coordinates[axis as 'x' | 'y' | 'z'] as unknown as ControlMock).value = value;
  }
  (subject.controls.inputMode as unknown as ControlMock).value = 'correspondence';
  (subject.controls.asset as unknown as ControlMock).value = 'asset-1';
  (subject.controls.pickPoint as unknown as ControlMock).onclick?.();
  subject.pointCallbacks.at(-1)?.([1, 2, 3]);
  canvas.dispatch('click', { clientX: 110, clientY: 70 } as MouseEvent);
  assert.deepEqual(subject.state.correspondences, [{ image_point: [0.5, 0.5], scan_point_mm: [1, 2, 3] }]);
  assert.equal(subject.isPointPicked(), false);
  assert.equal((subject.controls.coordinates.x as unknown as ControlMock).value, '');
});

test('rejects duplicate scan points and cancels point selection on mode changes', () => {
  const subject = harness();
  subject.bind();
  const canvas = subject.controls.canvas as unknown as ControlMock;
  const inputMode = subject.controls.inputMode as unknown as ControlMock;
  const asset = subject.controls.asset as unknown as ControlMock;
  inputMode.value = 'correspondence'; asset.value = 'asset-1';
  for (const [axis, value] of Object.entries({ x: '1', y: '2', z: '3' })) {
    (subject.controls.coordinates[axis as 'x' | 'y' | 'z'] as unknown as ControlMock).value = value;
  }
  canvas.dispatch('click', { clientX: 50, clientY: 50 } as MouseEvent);
  canvas.dispatch('click', { clientX: 60, clientY: 60 } as MouseEvent);
  assert.equal(subject.state.correspondences.length, 1);
  assert.match(subject.statuses.at(-1) ?? '', /each.scan.point.must.be.unique/);
  (subject.controls.undo as unknown as ControlMock).onclick?.();
  assert.equal(subject.state.correspondences.length, 0);
  canvas.dispatch('click', { clientX: 50, clientY: 50 } as MouseEvent);
  (subject.controls.clear as unknown as ControlMock).onclick?.();
  assert.equal(subject.state.correspondences.length, 0);
  assert.match(subject.statuses.at(-1) ?? '', /matching.points.cleared/);

  inputMode.value = 'outline';
  inputMode.onchange?.({ currentTarget: inputMode } as unknown as Event);
  assert.equal(subject.cancelCount(), 1);
  assert.deepEqual(subject.attributes.at(-1), ['aria-label', expectLine('photo.click.to.add.points.around.the.region')]);
});

test('caps correspondences at 64', () => {
  const subject = harness();
  subject.bind();
  (subject.controls.inputMode as unknown as ControlMock).value = 'correspondence';
  (subject.controls.asset as unknown as ControlMock).value = 'asset-1';
  for (const [axis, value] of Object.entries({ x: '1', y: '2', z: '3' })) {
    (subject.controls.coordinates[axis as 'x' | 'y' | 'z'] as unknown as ControlMock).value = value;
  }
  for (let index = 0; index < 64; index += 1) {
    subject.state.correspondences.push({ image_point: [0, 0], scan_point_mm: [index, 0, 0] });
  }
  (subject.controls.canvas as unknown as ControlMock).dispatch('click', { clientX: 110, clientY: 70 } as MouseEvent);
  assert.equal(subject.state.correspondences.length, 64);
  assert.match(subject.statuses.at(-1) ?? '', /up.to.64.matching.points/);
});

test('guards viewer selection against malformed points and source changes', () => {
  const subject = harness();
  subject.bind();
  const asset = subject.controls.asset as unknown as ControlMock;
  asset.value = 'asset-1';
  (subject.controls.pickPoint as unknown as ControlMock).onclick?.();
  const pick = subject.pointCallbacks[0];
  assert.ok(pick);
  pick([1, Number.NaN, 3]);
  assert.match(subject.texts.at(-1) ?? '', /point.could.not.be.read/);
  subject.setSelectedAssetId('asset-2');
  pick([1, 2, 3]);
  assert.match(subject.texts.at(-1) ?? '', /selected.scan.changed/);
});

function expectLine(value: string): string {
  return `${'app.loadPhotoAnnotationEditor.'}${value}:`;
}
