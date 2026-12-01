const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {attachViewerLifecycle} = require('../../web/viewer-lifecycle.js');

function fakeTarget() {
  const listeners = new Map();
  return {
    addEventListener(type, callback) { listeners.set(type, callback); },
    removeEventListener(type, callback) {
      if (listeners.get(type) === callback) listeners.delete(type);
    },
    dispatch(type, event = {}) { listeners.get(type)?.(event); },
    listeners,
  };
}

let observerCallback;
let observerDisconnected = false;
class FakeResizeObserver {
  constructor(callback) { observerCallback = callback; }
  observe(target) { this.target = target; }
  disconnect() { observerDisconnected = true; }
}

const canvas = fakeTarget();
const windowTarget = fakeTarget();
windowTarget.ResizeObserver = FakeResizeObserver;
let redraws = 0;
let losses = 0;
let restorations = 0;
const disconnect = attachViewerLifecycle(
  canvas,
  () => { redraws += 1; },
  () => { losses += 1; },
  () => { restorations += 1; },
  windowTarget,
);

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
attachViewerLifecycle(fakeTarget(), () => { fallbackRedraws += 1; }, null, null, fallbackWindow);
fallbackWindow.dispatch('resize');
assert.equal(fallbackRedraws, 1, 'window resize fallback works without ResizeObserver');

const viewerCanvas = fakeTarget();
viewerCanvas.clientWidth = 400;
viewerCanvas.clientHeight = 300;
viewerCanvas.width = 0;
viewerCanvas.height = 0;
viewerCanvas.setPointerCapture = () => {};
const viewerStatus = {textContent: ''};
let bufferUploads = 0;
let drawCalls = 0;
let nextBuffer = 0;
let glLost = false;
let failUpload = false;
const uploadedLengths = [];
const uploadedValues = [];
let viewportSize = null;
const gl = {
  COMPILE_STATUS: 1, LINK_STATUS: 2, VERTEX_SHADER: 3, FRAGMENT_SHADER: 4,
  ARRAY_BUFFER: 5, ELEMENT_ARRAY_BUFFER: 6, STATIC_DRAW: 7, FLOAT: 8,
  DEPTH_TEST: 9, LESS: 10, COLOR_BUFFER_BIT: 11, DEPTH_BUFFER_BIT: 12,
  POINTS: 13, TRIANGLES: 14, UNSIGNED_INT: 15,
  createShader: () => ({}), shaderSource() {}, compileShader() {},
  getShaderParameter: () => true, getShaderInfoLog: () => '',
  createProgram: () => ({}), attachShader() {}, linkProgram() {},
  getProgramParameter: () => true, getProgramInfoLog: () => '',
  createBuffer: () => ({id: ++nextBuffer}), getUniformLocation: () => ({}),
  viewport(_x, _y, width, height) { viewportSize = [width, height]; },
  clearColor() {}, enable() {}, depthFunc() {}, clearDepth() {}, clear() {},
  useProgram() {}, uniform3fv() {}, uniform1f() {}, uniform1i() {}, uniform3f() {},
  getAttribLocation: () => 0, enableVertexAttribArray() {}, bindBuffer() {},
  bufferData(target, data) {
    if (failUpload) throw new Error('simulated upload failure');
    if (!glLost) { bufferUploads += 1; uploadedLengths.push(data.length); uploadedValues.push(Array.from(data)); }
  }, vertexAttribPointer() {},
  drawArrays() { drawCalls += 1; }, drawElements() { drawCalls += 1; },
};
viewerCanvas.getContext = kind => kind === 'webgl2' ? gl : null;
const viewerWindow = fakeTarget();
viewerWindow.devicePixelRatio = 2;
viewerWindow.Scan2CADViewerLifecycle = {attachViewerLifecycle};
viewerWindow.ResizeObserver = FakeResizeObserver;
const heatmapMode = fakeTarget();
heatmapMode.value = 'scan';
heatmapMode.querySelector = () => ({setAttribute() {}, removeAttribute() {}});
const viewerDocument = {
  getElementById(id) {
    if (id === 'scan-viewport') return viewerCanvas;
    if (id === 'scan-viewport-status') return viewerStatus;
    if (id === 'viewer-heatmap-mode') return heatmapMode;
    return null;
  },
  querySelectorAll: () => [],
};
const i18n = require('../../web/app/i18n-core.js');
i18n.setLocale('cs');
const viewerSource = fs.readFileSync(require.resolve('../../web/viewer.js'), 'utf8');
const exposedViewerSource = viewerSource.replace(
  ' window.scan2cadViewer={',
  ' window.__testSelectFace=index=>{selectedCadFeatureId=null;selectedCadFaceIndex=index;draw()};\n window.scan2cadViewer={',
);
assert.notEqual(exposedViewerSource, viewerSource, 'test hook attaches inside the viewer closure');
vm.runInNewContext(exposedViewerSource, {
  window: viewerWindow,
  document: viewerDocument,
  Scan2CADI18n: i18n,
  console,
});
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
viewerWindow.scan2cadViewer.setDeviationHeatmap({
  points: group, groups: [group, [], [], [], []], totalCount: 2, maxDeviationMm: 1,
});
assert.deepEqual(uploadedValues.at(-1), Array.from(new Float32Array(group.flat())), 'heatmap buffer matches flat Float32 data');
group[0][0] = 9.5;
viewerWindow.scan2cadViewer.setView('front');
assert.deepEqual(uploadedValues.at(-1), Array.from(new Float32Array(group.flat())), 'redraw observes later data changes');
const sparse = [[4, , 6]];
viewerWindow.scan2cadViewer.setDeviationHeatmap({
  points: sparse, groups: [sparse, [], [], [], []], totalCount: 1, maxDeviationMm: 1,
});
assert.deepEqual(uploadedValues.at(-1), Array.from(new Float32Array(sparse.flat())), 'sparse data preserves existing flattening');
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

let boundedCandidates = null;
viewerWindow.Scan2CADViewerPicking = {
  pickProjectedFeaturePoints(candidates, _triangles, _bindings, _project, _tolerance, _id, cache) {
    boundedCandidates = candidates;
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
assert.deepEqual(Array.from(boundedCandidates, point => Array.from(point)), [[1.29,0,0],[-0.29,0,0]],
  'only scan points in selected feature bounds plus tolerance reach the picker');
