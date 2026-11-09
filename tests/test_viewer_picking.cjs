const assert = require('node:assert/strict');
const test = require('node:test');
const {pickProjectedPoint} = require('../web/viewer-picking.js');

test('picking returns a nearby visible sample and rejects a distant click', () => {
  const pts = [[10,10,4],[11,10,1],[40,40,1]];
  assert.deepEqual(pickProjectedPoint(pts, p=>p, 10, 10, 12), pts[1]);
  assert.equal(pickProjectedPoint(pts, p=>p, 80, 80, 12), null);
});

test('a much closer screen point wins even when another point is in front', () => {
  const pts = [[10,10,4],[16,10,1]];
  assert.deepEqual(pickProjectedPoint(pts, p=>p, 10, 10, 12), pts[0]);
});
