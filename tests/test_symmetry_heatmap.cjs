const assert = require('node:assert/strict');
const test = require('node:test');
const { buildSymmetryHeatmap } = require('../web/symmetry-heatmap.js');

const calibrated = { scaleMmPerUnit: 2, samplingResolutionMm: 0.1 };

test('mirror plane compares only observed reflected partners in millimeters', () => {
  const result = buildSymmetryHeatmap([[1.05, 0, 0], [-1, 0, 0]], {
    ...calibrated,
    mode: 'MIRROR_PLANE',
    plane: { point: [0, 0, 0], normal: [1, 0, 0] },
  });

  assert.deepEqual(result.deviationMm, [0.1, 0.1]);
  assert.equal(result.legend.unit, 'mm');
  assert.equal(result.measuredCount, 2);
});

test('missing reflected coverage stays unknown', () => {
  const result = buildSymmetryHeatmap([[1, 0, 0]], {
    ...calibrated,
    mode: 'MIRROR_PLANE',
    plane: { point: [0, 0, 0], normal: [1, 0, 0] },
  });

  assert.deepEqual(result.deviationMm, [null]);
  assert.equal(result.unknownCount, 1);
});

test('mirror cross compares both perpendicular planes across four quadrants', () => {
  const result = buildSymmetryHeatmap([
    [1, 1, 0], [-1, 1, 0], [1, -1, 0], [-1, -1, 0],
  ], {
    ...calibrated,
    mode: 'MIRROR_CROSS',
    cross: { origin: [0, 0, 0], normals: [[1, 0, 0], [0, 1, 0]] },
  });

  assert.deepEqual(result.deviationMm, [0, 0, 0, 0]);
  assert.equal(result.measuredCount, 4);
});

test('rotational profile compares all four measured sectors around a confirmed axis', () => {
  const result = buildSymmetryHeatmap([
    [1, 0, 0], [0, 1, 0], [-1, 0, 0], [0, -1, 0],
  ], {
    ...calibrated,
    mode: 'ROTATIONAL_AXIS',
    axis: { origin: [0, 0, 0], direction: [0, 0, 1] },
  });

  assert.deepEqual(result.deviationMm, [0, 0, 0, 0]);
});

test('excluded asymmetry remains unknown on both sides of a comparison', () => {
  const result = buildSymmetryHeatmap([[1, 0, 0], [-1, 0, 0]], {
    ...calibrated,
    mode: 'MIRROR_PLANE',
    plane: { point: [0, 0, 0], normal: [1, 0, 0] },
    exclusions: [{ center: [1, 0, 0], radius: 0.1 }],
  });

  assert.deepEqual(result.deviationMm, [null, null]);
});

test('uncalibrated or oversized viewer inputs fail closed', () => {
  assert.throws(() => buildSymmetryHeatmap([[1, 0, 0]], {
    mode: 'MIRROR_PLANE',
    plane: { point: [0, 0, 0], normal: [1, 0, 0] },
    samplingResolutionMm: 0.1,
  }), /CALIBRATION_REQUIRED/);
  assert.throws(() => buildSymmetryHeatmap(Array.from({ length: 5001 }, () => [0, 0, 0]), {
    ...calibrated,
    mode: 'MIRROR_PLANE',
    plane: { point: [0, 0, 0], normal: [1, 0, 0] },
  }), /TOO_MANY_POINTS/);
});
