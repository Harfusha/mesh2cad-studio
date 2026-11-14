'use strict';
const assert = require('node:assert/strict');
const {
  createCamera,
  getViewportAspect,
  transformWorldToView,
  projectPointToScreen,
  unprojectScreenRay,
  circleScreenAspectRatio,
} = require('../../web/camera-projection.js');
const {
  pickProjectedPoint,
  pickProjectedTriangles,
} = require('../../web/viewer-picking.js');

// 1. Test circle aspect ratio across various aspect ratios, DPRs, and zooms
const viewports = [
  { width: 960, height: 330, name: 'wide 960x330' },
  { width: 1920, height: 1080, name: '1080p 1920x1080' },
  { width: 500, height: 800, name: 'portrait 500x800' },
  { width: 1000, height: 1000, name: 'square 1000x1000' },
];
const zooms = [0.2, 1.0, 6.0];

for (const vp of viewports) {
  for (const zoom of zooms) {
    const camera = createCamera({
      center: [0, 0, 0],
      extent: 2.0,
      yaw: 0.0,
      pitch: 0.0,
      zoom,
    });
    const ratio = circleScreenAspectRatio([0, 0, 0], 0.5, camera, vp.width, vp.height);
    assert.ok(
      Number.isFinite(ratio),
      `Aspect ratio must be finite for ${vp.name} at zoom ${zoom}`,
    );
    assert.ok(
      ratio >= 0.99 && ratio <= 1.01,
      `Circle screen aspect ratio must be within 0.99-1.01 (got ${ratio}) for ${vp.name} at zoom ${zoom}`,
    );
  }
}

// 2. Test near clipping and points behind camera
const standardCamera = createCamera({
  center: [0, 0, 0],
  extent: 2.0,
  yaw: 0.0,
  pitch: 0.0,
  zoom: 1.0, // distance = 3.4
  nearClip: 0.1,
  farClip: 100.0,
});

// A point well behind camera (e.g., zz = 10, distance = 3.4 -> denom = -6.6)
const pointBehindCamera = [0, 0, 10.0];
const projBehind = projectPointToScreen(pointBehindCamera, standardCamera, 960, 330);
assert.ok(
  Number.isNaN(projBehind[0]) || projBehind[2] < 0,
  'Point behind camera must not have valid projected screen coordinates',
);

// A point just behind near plane
const pointNearClip = [0, 0, 3.35]; // denom = 3.4 - 3.35 = 0.05 < 0.1
const projNear = projectPointToScreen(pointNearClip, standardCamera, 960, 330);
assert.ok(
  Number.isNaN(projNear[0]) || projNear[2] < 0,
  'Point closer than near clipping plane must be clipped',
);

// A point visible in front of camera
const pointInFront = [0, 0, 0.0]; // denom = 3.4
const projFront = projectPointToScreen(pointInFront, standardCamera, 960, 330);
assert.ok(
  Number.isFinite(projFront[0]) && Number.isFinite(projFront[1]) && projFront[2] > 0,
  'Visible point in front of camera must produce valid screen coordinates',
);
assert.equal(Math.round(projFront[0]), 480);
assert.equal(Math.round(projFront[1]), 165);

// 3. Picking test: 0 hits behind camera
const testPoints = [
  pointInFront,
  pointBehindCamera,
  pointNearClip,
];
const projectFn = p => projectPointToScreen(p, standardCamera, 960, 330);

// Picking directly where behind point would have been if not clipped
const pickHit = pickProjectedPoint(testPoints, projectFn, 480, 165, 12);
assert.deepEqual(
  pickHit,
  pointInFront,
  'Only visible front point should be picked, never points behind camera or clipped',
);

// Picking with only behind-camera points must return null
const pickBehindOnly = pickProjectedPoint([pointBehindCamera, pointNearClip], projectFn, 480, 165, 50);
assert.equal(
  pickBehindOnly,
  null,
  'Picking points behind camera must yield exactly 0 hits',
);

// 4. Ray unprojection: Screen coordinate -> ray -> re-projection within 2px
for (const [sx, sy] of [[480, 165], [100, 50], [800, 280], [300, 200]]) {
  const ray = unprojectScreenRay(sx, sy, standardCamera, 960, 330);
  assert.ok(ray.direction.every(Number.isFinite));
  // Any point along the ray in front of near clip must re-project to (sx, sy)
  const t = ray.focalDistance;
  const samplePoint = [
    ray.origin[0] + ray.direction[0] * t,
    ray.origin[1] + ray.direction[1] * t,
    ray.origin[2] + ray.direction[2] * t,
  ];
  const reprojected = projectPointToScreen(samplePoint, standardCamera, 960, 330);
  assert.ok(Number.isFinite(reprojected[0]) && Number.isFinite(reprojected[1]));
  const pixelError = Math.hypot(reprojected[0] - sx, reprojected[1] - sy);
  assert.ok(
    pixelError <= 2.0,
    `Ray unprojection error must be <= 2px (got ${pixelError}px at (${sx}, ${sy}))`,
  );
}

// 5. Triangle picking with near/far clipping
const triangleFront = [[-0.5, -0.5, 0], [0.5, -0.5, 0], [0, 0.5, 0]];
const triangleBehind = [[-0.5, -0.5, 10], [0.5, -0.5, 10], [0, 0.5, 10]];

const triPick = pickProjectedTriangles([triangleBehind, triangleFront], projectFn, 480, 165);
assert.ok(triPick, 'Triangle picking must hit front triangle');
assert.equal(triPick.face_index, 1, 'Hit must be the front triangle (index 1), not behind camera');

const triPickBehindOnly = pickProjectedTriangles([triangleBehind], projectFn, 480, 165);
assert.equal(triPickBehindOnly, null, 'Triangle behind camera must yield 0 hits');

console.log('PASS: test_viewer_camera_projection.js (T3-03, T3-04 verified)');
