import assert from 'node:assert/strict';
import test from 'node:test';
import { calculateScaleFactor } from '../web/dist/app/scale-controls.mjs';
import { isEstimatedScaleReference } from '../web/dist/app/workflow.mjs';

test('scale factor requires finite positive lengths and stays within the supported range', () => {
  assert.equal(calculateScaleFactor(20, 25), 1.25);
  assert.equal(calculateScaleFactor(0, 25), null);
  assert.equal(calculateScaleFactor(20, 0), null);
  assert.equal(calculateScaleFactor(Number.POSITIVE_INFINITY, 25), null);
  assert.equal(calculateScaleFactor(1, 0.0000009), null);
  assert.equal(calculateScaleFactor(1, 1_000_001), null);
});

test('estimated scale references detect English and Czech wording independent of accents and case', () => {
  for (const reference of ['Approximate diameter', 'ESTIMATED length', 'odhad délky', 'Přibližná vzdálenost', 'měření cca 25 mm']) {
    assert.equal(isEstimatedScaleReference(reference), true, reference);
  }
  for (const reference of ['', 'Measured hole diameter: 25 mm']) {
    assert.equal(isEstimatedScaleReference(reference), false, reference);
  }
});
