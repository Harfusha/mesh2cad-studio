import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import vm from "node:vm";
import { loadClassicScript } from "../helpers/load_classic_script.mts";

const require = createRequire(import.meta.url);
interface ViewerLifecycleApi {
  attachViewerLifecycle(canvas: HTMLCanvasElement, redraw: () => void, onContextLost?: (() => void) | null,
    onContextRestored?: (() => void) | null, windowObject?: Window): () => void;
}
interface ViewerFitApi { fitVisibleGeometryZoom(options: ViewerFitOptions): number }
const { attachViewerLifecycle } = loadClassicScript<ViewerLifecycleApi>("viewer-lifecycle.js", "Scan2CADViewerLifecycle");
type Listener = (event: Event) => void;
interface FakeTarget {
  listeners: Map<string, Listener>;
  addEventListener(type: string, callback: Listener): void;
  removeEventListener(type: string, callback: Listener): void;
  dispatchEvent(event: Event): boolean;
  dispatch(type: string, event?: unknown): void;
  [name: string]: unknown;
}
interface ViewerApi {
  setPreview(data: unknown): void;
  setCadPreview(data: unknown): void;
  setDeviationHeatmap(data: unknown): void;
  clearDeviationHeatmap(): void;
  setDeviationTolerance(toleranceMm: number): void;
  setView(view: string): void;
  selectCadFeature(featureId: string): boolean;
}
interface ViewerWindow extends FakeTarget {
  devicePixelRatio: number;
  ResizeObserver: typeof FakeResizeObserver;
  Scan2CADViewerLifecycle: ViewerLifecycleApi;
  Scan2CADViewerFit?: ViewerFitApi;
  scan2cadViewer: ViewerApi;
  __testSelectFace(index: number): void;
  Scan2CADViewerPicking?: {
    validatePointCloud(points: unknown, maxPoints?: number): number[][];
    pickProjectedFeaturePoints(candidates: number[][], triangles: unknown, bindings: unknown,
      project: unknown, tolerance: unknown, featureId: string, cache: boolean): number[][];
  };
}

function fakeTarget(): FakeTarget {
  const listeners = new Map<string, Listener>();
  return {
    listeners,
    addEventListener(type: string, callback: Listener) { listeners.set(type, callback); },
    removeEventListener(type: string, callback: Listener) {
      if (listeners.get(type) === callback) listeners.delete(type);
    },
    dispatchEvent(event: Event) { listeners.get(event.type)?.(event); return true; },
    dispatch(type: string, event: unknown = new Event(type)) { listeners.get(type)?.(event as Event); },
  };
}

let observerCallback: (() => void) | undefined;
let observerDisconnected = false;
class FakeResizeObserver {
  readonly target?: unknown;
  constructor(callback: () => void) { observerCallback = callback; }
  observe(target: unknown) { (this as { target?: unknown }).target = target; }
  disconnect() { observerDisconnected = true; }
}

const canvas = fakeTarget();
const windowTarget = Object.assign(fakeTarget(), { ResizeObserver: FakeResizeObserver });
let redraws = 0;
let losses = 0;
let restorations = 0;
const disconnect = attachViewerLifecycle(
  canvas as unknown as HTMLCanvasElement,
  () => { redraws += 1; },
  () => { losses += 1; },
  () => { restorations += 1; },
  windowTarget as unknown as Window,
);

assert.ok(observerCallback);
observerCallback();
windowTarget.dispatch('resize');
assert.equal(redraws, 2, 'element and window resize both redraw the canvas');

let defaultPrevented = false;
canvas.dispatch('webglcontextlost', {
  preventDefault() { defaultPrevented = true; },
});
canvas.dispatch('webglcontextrestored');
assert.equal(defaultPrevented, true, 'context loss must permit browser restoration');
assert.equal(losses, 1);
assert.equal(restorations, 1);

disconnect();
assert.equal(observerDisconnected, true);
assert.equal(windowTarget.listeners.has('resize'), false);
assert.equal(canvas.listeners.has('webglcontextlost'), false);
assert.equal(canvas.listeners.has('webglcontextrestored'), false);

const fallbackWindow = fakeTarget();
let fallbackRedraws = 0;
attachViewerLifecycle(fakeTarget() as unknown as HTMLCanvasElement, () => { fallbackRedraws += 1; }, null, null, fallbackWindow as unknown as Window);
fallbackWindow.dispatch('resize');
assert.equal(fallbackRedraws, 1, 'window resize fallback works without ResizeObserver');

const viewerCanvas = Object.assign(fakeTarget(), {
  clientWidth: 400, clientHeight: 300, width: 0, height: 0,
  setPointerCapture() {}, getContext(_kind: string): unknown { return null; },
});
const viewerStatus = { textContent: "" };
const validatePointCloud = (points: unknown, maxPoints = 5000): number[][] => {
  if (!Array.isArray(points) || points.length > maxPoints) throw new Error("invalid point cloud");
  return points.map((point: unknown) => {
    if (!Array.isArray(point) || point.length !== 3 || !point.every(Number.isFinite)) throw new Error("invalid point");
    return point as number[];
  });
};
let bufferUploads = 0;
let drawCalls = 0;
let nextBuffer = 0;
let glLost = false;
let failUpload = false;
const uploadedLengths: number[] = [];
const uploadedValues: number[][] = [];
let viewportSize: [number, number] | null = null;
const gl = {
  COMPILE_STATUS: 1, LINK_STATUS: 2, VERTEX_SHADER: 3, FRAGMENT_SHADER: 4,
  ARRAY_BUFFER: 5, ELEMENT_ARRAY_BUFFER: 6, STATIC_DRAW: 7, FLOAT: 8,
  DEPTH_TEST: 9, LESS: 10, COLOR_BUFFER_BIT: 11, DEPTH_BUFFER_BIT: 12,
  POINTS: 13, TRIANGLES: 14, UNSIGNED_INT: 15,
  createShader: (): object => ({}), shaderSource() {}, compileShader() {},
  getShaderParameter: () => true, getShaderInfoLog: () => '',
  createProgram: (): object => ({}), attachShader() {}, linkProgram() {},
  getProgramParameter: () => true, getProgramInfoLog: () => '',
  createBuffer: () => ({id: ++nextBuffer}), getUniformLocation: (): object => ({}),
  viewport(_x: number, _y: number, width: number, height: number) { viewportSize = [width, height]; },
  clearColor() {}, enable() {}, depthFunc() {}, clearDepth() {}, clear() {},
  useProgram() {}, uniform3fv() {}, uniform1f() {}, uniform1i() {}, uniform3f() {},
  getAttribLocation: () => 0, enableVertexAttribArray() {}, bindBuffer() {},
  bufferData(_target: number, data: ArrayLike<number>) {
    if (failUpload) throw new Error('simulated upload failure');
    if (!glLost) { bufferUploads += 1; uploadedLengths.push(data.length); uploadedValues.push(Array.from(data)); }
  }, vertexAttribPointer() {},
  drawArrays() { drawCalls += 1; }, drawElements() { drawCalls += 1; },
};
viewerCanvas.getContext = (kind: string) => kind === 'webgl2' ? gl : null;
const viewerWindow: ViewerWindow = Object.assign(fakeTarget(), {
  devicePixelRatio: 2,
  Scan2CADViewerLifecycle: { attachViewerLifecycle },
  ResizeObserver: FakeResizeObserver,
  Scan2CADViewerPicking: { validatePointCloud, pickProjectedFeaturePoints: () => [] },
  scan2cadViewer: {} as ViewerApi,
  __testSelectFace(_index: number) {},
});
const heatmapMode = Object.assign(fakeTarget(), {
  value: 'scan',
  querySelector: (_selector: string) => ({setAttribute(_name: string, _value: string) {}, removeAttribute(_name: string) {}}),
});
const viewerDocument = {
  querySelector(selector: string) {
    if (selector === '#scan-viewport') return viewerCanvas;
    if (selector === '#scan-axis-segments') return {replaceChildren() {}, appendChild() {}};
    if (selector === '#viewer-heatmap-mode') return heatmapMode;
    return null;
  },
  getElementById(id: string) {
    if (id === 'scan-viewport') return viewerCanvas;
    if (id === 'scan-viewport-status') return viewerStatus;
    if (id === 'viewer-heatmap-mode') return heatmapMode;
    return null;
  },
  querySelectorAll: () => [],
};
const i18n = require('../../web/dist/app/i18n-core.js') as { setLocale(locale: "cs"): string };
i18n.setLocale('cs');
Object.assign(viewerWindow, {Scan2CADI18n: i18n});
const evidenceSource = readFileSync(path.resolve('web/dist/viewer-evidence.js'), 'utf8');
vm.runInNewContext(evidenceSource, { globalThis: viewerWindow });
const scanPreviewSource = readFileSync(path.resolve('web/dist/viewer-scan-preview.js'), 'utf8');
vm.runInNewContext(scanPreviewSource, { globalThis: viewerWindow });
const cadPreviewSource = readFileSync(path.resolve('web/dist/viewer-cad-preview.js'), 'utf8');
vm.runInNewContext(cadPreviewSource, { globalThis: viewerWindow });
const featureSelectionSource = readFileSync(path.resolve('web/dist/viewer-feature-selection.js'), 'utf8');
vm.runInNewContext(featureSelectionSource, { globalThis: viewerWindow });
const heatmapSource = readFileSync(path.resolve('web/dist/deviation-heatmap.js'), 'utf8');
vm.runInNewContext(heatmapSource, { window: viewerWindow, globalThis: viewerWindow });
const cameraSource = readFileSync(path.resolve('web/dist/camera-projection.js'), 'utf8');
vm.runInNewContext(cameraSource, { window: viewerWindow, globalThis: viewerWindow });
const fitSource = readFileSync(path.resolve('web/dist/viewer-fit.js'), 'utf8');
vm.runInNewContext(fitSource, { window: viewerWindow, globalThis: viewerWindow });
const symmetryControllerSource = readFileSync(path.resolve('web/dist/viewer-symmetry-controller.js'), 'utf8');
vm.runInNewContext(symmetryControllerSource, { window: viewerWindow, globalThis: viewerWindow });
const deviationControllerSource = readFileSync(path.resolve('web/dist/viewer-deviation-controller.js'), 'utf8');
vm.runInNewContext(deviationControllerSource, { window: viewerWindow, globalThis: viewerWindow });
const fixtureComparisonSource = readFileSync(path.resolve('web/dist/viewer-fixture-comparison.js'), 'utf8');
vm.runInNewContext(fixtureComparisonSource, { window: viewerWindow, globalThis: viewerWindow });
const axisGizmoSource = readFileSync(path.resolve('web/dist/viewer-axis-gizmo.js'), 'utf8');
vm.runInNewContext(axisGizmoSource, { window: viewerWindow, globalThis: viewerWindow });
const caliperOverlaySource = readFileSync(path.resolve('web/dist/viewer-caliper-overlay.js'), 'utf8');
vm.runInNewContext(caliperOverlaySource, { window: viewerWindow, globalThis: viewerWindow });
const triadOverlaySource = readFileSync(path.resolve('web/dist/viewer-triad-overlay.js'), 'utf8');
vm.runInNewContext(triadOverlaySource, { window: viewerWindow, globalThis: viewerWindow });
const protectedRegionsSource = readFileSync(path.resolve('web/dist/viewer-protected-regions.js'), 'utf8');
vm.runInNewContext(protectedRegionsSource, { window: viewerWindow, globalThis: viewerWindow });
const unknownRegionsSource = readFileSync(path.resolve('web/dist/viewer-unknown-regions.js'), 'utf8');
vm.runInNewContext(unknownRegionsSource, { window: viewerWindow, globalThis: viewerWindow });
const viewerSource = readFileSync(path.resolve('web/dist/viewer.js'), 'utf8');
const exposedViewerSource = viewerSource.replace(
  '        window.scan2cadViewer = {',
  '        window.__testSelectFace = index => { selectedCadFeatureId = null; selectedCadFaceIndex = index; draw(); };\n        window.scan2cadViewer = {',
);
assert.notEqual(exposedViewerSource, viewerSource, 'test hook attaches inside the viewer closure');
vm.runInNewContext(exposedViewerSource, {
  window: viewerWindow,
  globalThis: viewerWindow,
  document: viewerDocument,
  Event,
  Scan2CADI18n: i18n,
  console,
} as unknown as vm.Context);
viewerWindow.scan2cadViewer.setPreview({
  status: 'PREVIEW_ONLY',
  display_points: [[0, 0, 0], [1, 0, 0]],
  total_sampled_surface_points: 2,
  units: 'mm',
  bounds: {min: [0, 0, 0], max: [1, 1, 1], extents: [1, 1, 1]},
});
assert.deepEqual([viewerCanvas.width, viewerCanvas.height], [800, 600],
  'high-DPI backing buffer must match the CSS viewport at capped device scale');
assert.deepEqual(viewportSize, [800, 600], 'WebGL viewport must use the high-DPI backing buffer');
const uploadsBeforeRestore = bufferUploads;
const drawsBeforeRestore = drawCalls;
let preventRestore = false;
glLost = true;
viewerCanvas.dispatch('webglcontextlost', {preventDefault() { preventRestore = true; }});
viewerWindow.scan2cadViewer.setPreview({
  status: 'PREVIEW_ONLY',
  display_points: [[4, 5, 6]],
  total_sampled_surface_points: 1,
  units: 'mm',
  bounds: {min: [4, 5, 6], max: [5, 6, 7], extents: [1, 1, 1]},
});
glLost = false;
viewerCanvas.dispatch('webglcontextrestored');
assert.equal(preventRestore, true, 'viewer permits browser context restoration');
assert.ok(bufferUploads >= uploadsBeforeRestore + 4, 'viewer reuploads current preview layers');
assert.ok(uploadedLengths.slice(uploadsBeforeRestore).includes(3), 'viewer reuploads the latest CPU preview');
assert.ok(drawCalls > drawsBeforeRestore, 'viewer draws again after WebGL restoration');
assert.match(viewerStatus.textContent, /1 z 1 bodů/, 'viewer keeps status for data received while context was lost');

const group = [[1.25, -0, 3.5], [4, 5, 6]];
const firstGroupPoint = group[0];
assert.ok(firstGroupPoint);
viewerWindow.scan2cadViewer.setDeviationHeatmap({
  points: group, groups: [group, [], [], [], []], totalCount: 2, maxDeviationMm: 1,
});
assert.deepEqual(uploadedValues.at(-1), Array.from(new Float32Array(group.flat())), 'heatmap buffer matches flat Float32 data');
firstGroupPoint[0] = 9.5;
viewerWindow.scan2cadViewer.setView('front');
assert.deepEqual(uploadedValues.at(-1), Array.from(new Float32Array(group.flat())), 'redraw observes later data changes');
const sparseRow = new Array<number>(3);
sparseRow[0] = 4;
sparseRow[2] = 6;
const sparse = [sparseRow];
viewerWindow.scan2cadViewer.setDeviationHeatmap({
  points: sparse, groups: [sparse, [], [], [], []], totalCount: 1, maxDeviationMm: 1,
});
assert.deepEqual(uploadedValues.at(-1), Array.from(new Float32Array(sparse.flat())), 'sparse data preserves existing flattening');
viewerWindow.scan2cadViewer.setDeviationTolerance(0.25);
assert.deepEqual(uploadedValues.at(-1), Array.from(new Float32Array(sparse.flat())), 'tolerance update preserves the loaded heatmap points');
glLost = true;
viewerCanvas.dispatch('webglcontextlost', {preventDefault() {}});
glLost = false;
viewerCanvas.dispatch('webglcontextrestored');
assert.deepEqual(uploadedValues.at(-1), Array.from(new Float32Array(sparse.flat())), 'restored context receives current heatmap data');

viewerWindow.scan2cadViewer.clearDeviationHeatmap();
viewerWindow.scan2cadViewer.setCadPreview({
  status: 'PREVIEW_ONLY', units: 'source_units',
  display_vertices: [[0,0,0],[1,0,0],[0,1,0],[1,1,0]],
  display_faces: [[0,1,2],[1,3,2]],
  display_face_bindings: [
    {feature_id:'A', parameter_key:'a'}, {feature_id:'B', parameter_key:'b'},
  ],
});
assert.equal(viewerWindow.scan2cadViewer.selectCadFeature('A'), true);
assert.deepEqual(uploadedValues.at(-1), [0,0,0,1,0,0,0,1,0]);
const featureUploads = bufferUploads;
viewerWindow.scan2cadViewer.setView('front');
assert.equal(bufferUploads, featureUploads, 'camera redraw reuses the selected feature buffer');
viewerWindow.__testSelectFace(1);
assert.deepEqual(uploadedValues.at(-1), [1,0,0,1,1,0,0,1,0], 'individual face overwrites the highlight buffer');
assert.equal(viewerWindow.scan2cadViewer.selectCadFeature('A'), true);
assert.deepEqual(uploadedValues.at(-1), [0,0,0,1,0,0,0,1,0], 'feature is reuploaded after individual face');
assert.equal(viewerWindow.scan2cadViewer.selectCadFeature('B'), true);
assert.deepEqual(uploadedValues.at(-1), [1,0,0,1,1,0,0,1,0], 'feature change uploads new geometry');
failUpload = true;
assert.throws(() => viewerWindow.scan2cadViewer.selectCadFeature('A'), /simulated upload failure/);
failUpload = false;
viewerWindow.scan2cadViewer.setView('front');
assert.deepEqual(uploadedValues.at(-1), [0,0,0,1,0,0,0,1,0], 'returning to a feature restores its geometry');
viewerWindow.scan2cadViewer.setCadPreview({
  status:'PREVIEW_ONLY', units:'source_units',
  display_vertices:[[10,0,0],[11,0,0],[10,1,0]], display_faces:[[0,1,2]],
  display_face_bindings:[{feature_id:'A', parameter_key:'a'}],
});
assert.equal(viewerWindow.scan2cadViewer.selectCadFeature('A'), true);
assert.deepEqual(uploadedValues.at(-1), [10,0,0,11,0,0,10,1,0], 'replacement mesh invalidates cached feature');
glLost = true;
viewerCanvas.dispatch('webglcontextlost', {preventDefault() {}});
glLost = false;
viewerCanvas.dispatch('webglcontextrestored');
assert.deepEqual(uploadedValues.at(-1), [10,0,0,11,0,0,10,1,0], 'context restore reuploads selected feature');

const selectedCandidates: { value: number[][] | null } = { value: null };
viewerWindow.Scan2CADViewerPicking = {
  validatePointCloud,
  pickProjectedFeaturePoints(candidates, _triangles, _bindings, _project, _tolerance, _id, cache) {
    selectedCandidates.value = candidates;
    assert.equal(cache, true);
    return [];
  },
};
viewerWindow.scan2cadViewer.setPreview({
  status:'PREVIEW_ONLY', units:'mm', frame_id:'PART_LOCAL', sampling_resolution_mm:0.1,
  display_points:[[1.29,0,0],[1.31,0,0],[-0.29,0,0],[-0.31,0,0],[10,0,0]],
  bounds:{min:[-1,-1,-1],max:[11,1,1],extents:[12,2,2]},
});
viewerWindow.scan2cadViewer.setCadPreview({
  status:'PREVIEW_ONLY', units:'mm', frame_id:'PART_LOCAL', sampling_resolution_mm_estimate:0.1,
  display_vertices:[[0,0,0],[1,0,0],[0,1,0],[10,0,0],[11,0,0],[10,1,0]],
  display_faces:[[0,1,2],[3,4,5]],
  display_face_bindings:[{feature_id:'A',parameter_key:'a'},{feature_id:'B',parameter_key:'b'}],
});
assert.equal(viewerWindow.scan2cadViewer.selectCadFeature('A'), true);
const boundedCandidates = selectedCandidates.value;
assert.ok(boundedCandidates);
assert.deepEqual(Array.from(boundedCandidates, point => Array.from(point)), [[1.29,0,0],[-0.29,0,0]],
  'only scan points in selected feature bounds plus tolerance reach the picker');
