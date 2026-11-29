// These regression cases explicitly exercise Czech copy; first-run English is tested in test_i18n.cjs.
require('../web/app/i18n-core.js').setLocale('cs');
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
  assert.throws(() => nbv.computeNbvArrowGeometry({}), /Údaje doporučeného pohledu nejsou platné/);
  assert.throws(() => nbv.computeNbvArrowGeometry({ position: [0, 0, 0], look_at: [0, 0, 0] }), /Příliš krátký vektor pohledu/);
});

test('formatNbvGuidance formats human-readable Czech localized guidance', () => {
  const text = nbv.formatNbvGuidance({
    azimuth_deg: 45.2,
    elevation_deg: 30.1,
    recommends_flip: true,
    hud_guidance_text: 'Original diagnostic text',
  });
  assert.ok(text.includes('azimut 45°'));
  assert.ok(text.includes('výška 30°'));
  assert.ok(text.includes('Otočte díl'));
  assert.ok(!text.includes('Original diagnostic text'));
});

test('uncertaintyToRgb maps 0 to green and 1 to red', () => {
  const green = nbv.uncertaintyToRgb(0.0);
  assert.deepEqual(green, [0, 255, 0]);

  const red = nbv.uncertaintyToRgb(1.0);
  assert.deepEqual(red, [255, 0, 0]);

  const mid = nbv.uncertaintyToRgb(0.5);
  assert.deepEqual(mid, [255, 255, 0]);

  // F-056: NaN / non-finite uncertainty maps to neutral gray [128, 128, 128], not green!
  const nanColor = nbv.uncertaintyToRgb(NaN);
  assert.deepEqual(nanColor, [128, 128, 128]);

  const undefinedColor = nbv.uncertaintyToRgb(undefined);
  assert.deepEqual(undefinedColor, [128, 128, 128]);
});

test('computeNbvArrowGeometry rejects non-finite coordinates (F-056)', () => {
  assert.throws(() => nbv.computeNbvArrowGeometry({ position: [0, NaN, 100], look_at: [0, 0, 0] }), /konečná 3D čísla/);
  assert.throws(() => nbv.computeNbvArrowGeometry({ position: [0, 0, 100], look_at: [0, Infinity, 0] }), /konečná 3D čísla/);
  assert.throws(() => nbv.computeNbvArrowGeometry({ position: [0, 0], look_at: [0, 0, 0] }), /konečná 3D čísla/);
});

test('buildNbvLineSegments returns 3D line segments for viewer (F-056)', () => {
  const data = {
    position: [0, 0, 100],
    look_at: [0, 0, 0],
  };
  const segs = nbv.buildNbvLineSegments(data);
  assert.ok(Array.isArray(segs));
  assert.equal(segs.length % 6, 0); // 3D point pairs
});

test('renderNbvInViewer and clearNbvInViewer connect to viewer interface (F-056)', () => {
  let cleared = false;
  let linesSpec = null;
  const mockViewer = {
    setGhostWireframe(spec) { linesSpec = spec; },
    clearGhostWireframe() { cleared = true; linesSpec = null; },
  };

  const ok = nbv.renderNbvInViewer(mockViewer, { position: [10, 20, 30], look_at: [0, 0, 0] });
  assert.equal(ok, true);
  assert.ok(linesSpec);
  assert.equal(linesSpec.type, 'lines');

  const okClear = nbv.clearNbvInViewer(mockViewer);
  assert.equal(okClear, true);
  assert.equal(cleared, true);
  assert.equal(linesSpec, null);
});
