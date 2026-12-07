import assert from 'node:assert/strict';
import test from 'node:test';
import { createCleaningReviewChangeActions } from '../web/app/cleaning-review-change-actions.mts';

function fixture(kind: string | null) {
  const calls: string[] = [];
  const actions = createCleaningReviewChangeActions({
    workflow: () => kind === null ? null : { kind },
    resetSymmetryMap: () => calls.push('reset-map'),
    incrementGeneration: () => calls.push('generation'),
    markAxisDirty: () => calls.push('axis-dirty'),
    clearConfirmation: () => calls.push('clear-confirmation'),
    markCrossPreviewStale: () => calls.push('stale-preview'),
    clearManualCutPreview: () => calls.push('clear-manual-preview'),
    hideComparison: () => calls.push('hide-comparison'),
    showAdjust: () => calls.push('show-adjust'),
    showReviewMessage: key => calls.push(`message:${key}`),
  });
  return { actions, calls };
}

test('marks a manual cut review stale after every dependent UI update', () => {
  const subject = fixture('MANUAL_FIXTURE_CUT');
  subject.actions.markCleaningChanged();
  assert.deepEqual(subject.calls, [
    'reset-map', 'generation', 'axis-dirty', 'clear-confirmation', 'stale-preview',
    'clear-manual-preview', 'hide-comparison', 'show-adjust',
    'message:app.markCleaningChanged.the.region.changed.preview.the.proposal.again.before',
  ]);
});

test('marks non-cut cleaning review stale without manual-cut effects', () => {
  const subject = fixture('MIRROR_CROSS');
  subject.actions.markCleaningChanged();
  assert.equal(subject.calls.includes('clear-manual-preview'), false);
  assert.equal(subject.calls.includes('hide-comparison'), false);
  assert.equal(subject.calls.at(-1), 'message:app.markCleaningChanged.the.region.changed.preview.the.proposal.again.before');
});

test('advances generation even without active workflow but skips review effects', () => {
  const subject = fixture(null);
  subject.actions.markCleaningChanged();
  assert.deepEqual(subject.calls, ['reset-map', 'generation']);
});

test('marks axis edits stale regardless of workflow presence', () => {
  const subject = fixture(null);
  subject.actions.markAxisChanged();
  assert.deepEqual(subject.calls, ['reset-map', 'generation', 'axis-dirty', 'clear-confirmation', 'stale-preview']);
});
