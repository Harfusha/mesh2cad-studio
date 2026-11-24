const assert = require('node:assert/strict');
const test = require('node:test');
const nbv = require('../web/nbv-overlay.js');

test('computeNbvArrowGeometry computes valid 3D shaft and arrowhead segments', () => {
  const data = {
    position: [0, 0, 300],
    look_at: [0, 0, 0],
    azimuth_deg: 90,
    elevation_deg: 45,
    hud_guidance_text: 'Vyfoť shora',
  };

  const res = nbv.computeNbvArrowGeometry(data);
  assert.ok(res.shaft);
  assert.equal(res.shaft.length, 2);
  assert.deepEqual(res.shaft[0], [0, 0, 300]);
  assert.equal(res.head.length, 3);
  assert.deepEqual(res.target, [0, 0, 0]);
});

test('computeNbvArrowGeometry rejects invalid positions or look_at', () => {
  assert.throws(() => nbv.computeNbvArrowGeometry({}), /Neplatná data pro Next Best View/);
  assert.throws(() => nbv.computeNbvArrowGeometry({ position: [0, 0, 0], look_at: [0, 0, 0] }), /Příliš krátký vektor pohledu/);
});

test('formatNbvGuidance formats human-readable Czech localized guidance', () => {
  const text = nbv.formatNbvGuidance({
    azimuth_deg: 45.2,
    elevation_deg: 30.1,
    hud_guidance_text: 'Vyfoť spodní stranu',
  });
  assert.ok(text.includes('Azimut 45°'));
  assert.ok(text.includes('Elevace 30°'));
  assert.ok(text.includes('Vyfoť spodní stranu'));
});

test('uncertaintyToRgb maps 0 to green and 1 to red', () => {
  const green = nbv.uncertaintyToRgb(0.0);
  assert.deepEqual(green, [0, 255, 0]);

  const red = nbv.uncertaintyToRgb(1.0);
  assert.deepEqual(red, [255, 0, 0]);

  const mid = nbv.uncertaintyToRgb(0.5);
  assert.deepEqual(mid, [255, 255, 0]);
});
