import assert from 'node:assert/strict';
import test from 'node:test';
import { canConfirmCleaning, type CleaningReviewGate } from '../web/app/cleaning-confirmation-gate.mts';

const meshReview: CleaningReviewGate = { kind: 'MANUAL_FIXTURE_CUT', status: 'REVIEW_REQUIRED', meshMaskSha256: 'mask-hash' };

test('requires a current review, explicit confirmation and clean axis', () => {
  assert.equal(canConfirmCleaning(meshReview, true, true, true), false);
  assert.equal(canConfirmCleaning({ ...meshReview, status: 'CONFIRMED' }, true, false, true), false);
  assert.equal(canConfirmCleaning(meshReview, false, false, true), false);
  assert.equal(canConfirmCleaning(meshReview, true, false, true), true);
});

test('requires face acknowledgement and mask hash for mesh proposals', () => {
  assert.equal(canConfirmCleaning(meshReview, true, false, false), false);
  assert.equal(canConfirmCleaning({ ...meshReview, meshMaskSha256: '' }, true, false, true), false);
});

test('allows statistical outlier review without mesh acknowledgement', () => {
  const outlier: CleaningReviewGate = { kind: 'STATISTICAL_OUTLIER_REMOVAL', status: 'REVIEW_REQUIRED' };
  assert.equal(canConfirmCleaning(outlier, true, false, false), true);
});

test('rejects unknown proposal kinds', () => {
  assert.equal(canConfirmCleaning({ kind: 'UNKNOWN', status: 'REVIEW_REQUIRED' }, true, false, true), false);
});
