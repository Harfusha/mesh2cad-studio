const assert = require('node:assert/strict');
const {pickProjectedPoint, pickProjectedTriangles} = require('../../web/viewer-picking.js');

function projected(point) {
  return [point.screenX, point.screenY, point.depth];
}

const front = {id: 'front', screenX: 20, screenY: 20, depth: 1.0};
const back = {id: 'back', screenX: 20, screenY: 20, depth: 2.0};
assert.equal(
  pickProjectedPoint([back, front], projected, 20, 20, 12),
  front,
  'same-XY overlap must resolve to the visible front point, independent of input order',
);

const fartherButCloserPixel = {id: 'pixel', screenX: 20, screenY: 20, depth: 2.0};
const nearerButOutsideTie = {id: 'near', screenX: 24, screenY: 20, depth: 1.0};
assert.equal(
  pickProjectedPoint([nearerButOutsideTie, fartherButCloserPixel], projected, 20, 20, 12),
  fartherButCloserPixel,
  'a nearby front point must not steal a pick from a distinct pixel surface',
);

assert.equal(
  pickProjectedPoint([{screenX: 20, screenY: 20, depth: 0}], projected, 20, 20, 12),
  null,
  'invalid/nonpositive camera depth must not be selectable',
);

const frontTriangle = [[0, 0, 1], [1, 0, 1], [0, 1, 1]];
const rearTriangle = [[0, 0, 0], [1, 0, 0], [0, 1, 0]];
function projectTrianglePoint([x, y, z]) {
  const depth = 3 - z;
  return [x / depth, y / depth, depth];
}
const trianglePick = pickProjectedTriangles(
  [rearTriangle, frontTriangle],
  projectTrianglePoint,
  0.1,
  0.1,
);
assert.ok(trianglePick);
assert.equal(trianglePick.point[2], 1, 'triangle picking must choose the front surface');
assert.equal(trianglePick.face_index, 1);
assert.equal(pickProjectedTriangles([], projectTrianglePoint, 0.1, 0.1), null,
  'empty or unknown surface must not synthesize a hit');

const thinFront = [[0, 0, 0.999], [1, 0, 0.999], [0, 1, 0.999]];
const thinBack = [[0, 0, 1], [1, 0, 1], [0, 1, 1]];
const thinWallPick = pickProjectedTriangles([thinBack, thinFront], point => point, 0.1, 0.1);
assert.equal(thinWallPick.face_index, 1,
  'sub-pixel separation must still select the nearer thin wall');

const ring = [
  [[-1, 0.3, 1], [1, 0.3, 1], [1, 1, 1]],
  [[-1, 0.3, 1], [1, 1, 1], [-1, 1, 1]],
  [[-1, -1, 1], [1, -1, 1], [1, -0.3, 1]],
  [[-1, -1, 1], [1, -0.3, 1], [-1, -0.3, 1]],
  [[-1, -0.3, 1], [-0.3, -0.3, 1], [-0.3, 0.3, 1]],
  [[-1, -0.3, 1], [-0.3, 0.3, 1], [-1, 0.3, 1]],
  [[0.3, -0.3, 1], [1, -0.3, 1], [1, 0.3, 1]],
  [[0.3, -0.3, 1], [1, 0.3, 1], [0.3, 0.3, 1]],
];
const rearInHole = [[-0.5, -0.5, 0], [0.5, -0.5, 0], [0, 0.5, 0]];
const holePick = pickProjectedTriangles([...ring, rearInHole], projectTrianglePoint, 0, 0);
assert.equal(holePick.face_index, 8,
  'a click through a mesh opening must reach the visible rear surface');
assert.equal(pickProjectedTriangles(ring, projectTrianglePoint, 0, 0), null,
  'an opening with no rear surface must remain unselected');

const sharedEdgePick = pickProjectedTriangles(
  [frontTriangle, [[1, 0, 1], [1, 1, 1], [0, 1, 1]]],
  point => point,
  0.5,
  0.5,
);
assert.ok(sharedEdgePick && sharedEdgePick.point.every(Number.isFinite),
  'a click on a shared triangle edge must return a real surface point');
