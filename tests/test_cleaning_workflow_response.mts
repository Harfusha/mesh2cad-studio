import assert from 'node:assert/strict';
import test from 'node:test';
import { parseCleaningWorkflowResponse } from '../web/app/cleaning-workflow-response.mts';

test('parses a workflow review response and preserves backend fields', () => {
  assert.deepEqual(parseCleaningWorkflowResponse({ status: 'REVIEW_REQUIRED', revision: 3 }, 'MIRROR_PLANE'), {
    status: 'REVIEW_REQUIRED', revision: 3, kind: 'MIRROR_PLANE', mesh_review: null,
  });
});

test('rejects malformed workflow review responses', () => {
  for (const value of [
    null, [], 'invalid', {}, { status: '' }, { status: 4 }, { status: 'REVIEW_REQUIRED', revision: -1 },
    { status: 'REVIEW_REQUIRED', reason: 7 }, { status: 'REVIEW_REQUIRED', mesh_review: [] },
    { status: 'REVIEW_REQUIRED', plane: { point: [], normal: 'bad' } }, { status: 'REVIEW_REQUIRED', unknown_regions: [null] },
  ]) {
    assert.equal(parseCleaningWorkflowResponse(value, 'MIRROR_PLANE'), null);
  }
});
