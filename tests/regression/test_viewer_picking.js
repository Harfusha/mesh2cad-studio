'use strict';
const assert = require('node:assert/strict');
const {
  pickProjectedPoint,
  pickProjectedPointsInPolygon,
  pickProjectedTriangles,
} = require('../../web/viewer-picking.js');

const points=[
  [0,0,1], [1,0,1], [2,0,1], [1,1,1],
  [1,0,2], // Hidden behind the nearer point in the same projected cell.
  [8,8,1],
];
const project=point=>[point[0],point[1],point[2]];
assert.deepEqual(
  pickProjectedPointsInPolygon(points,project,[[0,0],[3,0],[3,3],[0,3]],8,1),
  [[0,0,1],[1,0,1],[2,0,1],[1,1,1]],
);
assert.deepEqual(pickProjectedPointsInPolygon(points,project,[[0,0],[3,0],[3,3],[0,3]],2,1),[[0,0,1],[2,0,1]]);
assert.throws(()=>pickProjectedPointsInPolygon(points,project,[[0,0],[1,1]],8,1),/INVALID_SELECTION_POLYGON/);

const overlappingPoints=[[0,0,5],[0,0,2]];
assert.deepEqual(
  pickProjectedPoint(overlappingPoints,project,0,0,1),
  [0,0,2],
  'point picking selects the visible front point independent of input order',
);
assert.deepEqual(
  pickProjectedPoint([...overlappingPoints].reverse(),project,0,0,1),
  [0,0,2],
);

const front=[[0,0,2],[2,0,2],[0,2,2]];
const back=[[0,0,5],[2,0,5],[0,2,5]];
for (const triangles of [[back,front],[front,back]]) {
  const hit=pickProjectedTriangles(triangles,project,0.5,0.5);
  assert.equal(hit.depth,2,'triangle picking returns the nearest visible surface');
  assert.deepEqual(hit.point,[0.5,0.5,2]);
}
assert.equal(
  pickProjectedTriangles([front],project,1.75,1.75),
  null,
  'triangle picking leaves unobserved space empty instead of filling a hole',
);
