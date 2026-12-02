const { test } = require('node:test');
const assert = require('node:assert/strict');
const policy = import('../web/app/workflow.mjs');

const project = { id: 'project-1' };
const asset = { asset_id: 'scan-1', source_kind: 'ORIGINAL_RAW', calibrated: false };
const ready = () => ({ project, asset: { ...asset, calibrated: true }, cadReconstructionAvailable: true });

test('empty, selected and confirmed scans unlock only evidence-backed stages', async () => {
  const { deriveWorkflow, canVisitStage } = await policy;
  const empty = deriveWorkflow({ project });
  assert.equal(canVisitStage(empty, 1), true);
  for (const stage of [2, 3, 4, 0, 5, '2']) assert.equal(canVisitStage(empty, stage), false);
  const selected = deriveWorkflow({ project, asset, cadReconstructionAvailable: true }, { scaleSelected: true });
  assert.equal(selected.canPrepare, true);
  assert.equal(selected.canBuild, false);
  assert.deepEqual(selected.completed, [true, false, false, false]);
  assert.equal(canVisitStage(selected, 3), false);
  assert.equal(deriveWorkflow(ready()).canBuild, true);
});

test('estimated units, derived input and pending alignment cannot start reconstruction', async () => {
  const { deriveWorkflow } = await policy;
  assert.equal(deriveWorkflow({ project, asset }, { scaleSelected: true, estimatedScale: true }).canPrepare, false);
  assert.equal(deriveWorkflow({ ...ready(), asset: { ...asset, calibrated: true, source_kind: 'DERIVED_CAD' } }).canBuild, false);
  const multiple = deriveWorkflow({ ...ready(), pendingMultiscanAssetIds: ['a', 'b'] });
  assert.equal(multiple.canBuild, false);
  assert.equal(multiple.canPrepare, true);
  assert.equal(multiple.completed[1], false);
});

test('running and paused jobs retain a recovery path and prevent duplicate submissions', async () => {
  const { deriveWorkflow, nextAction } = await policy;
  for (const status of ['QUEUED', 'RUNNING', 'PAUSE_REQUESTED', 'CANCEL_REQUESTED']) {
    const flow = deriveWorkflow({ ...ready(), reconstructionJob: { status } });
    assert.equal(flow.canBuild, false);
    assert.equal(flow.canPrepare, false);
    assert.equal(nextAction(flow, 3).action, 'wait');
  }
  for (const status of ['PAUSED', 'INTERRUPTED']) {
    const flow = deriveWorkflow({ ...ready(), reconstructionJob: { status } });
    assert.equal(flow.canBuild, false);
    assert.equal(nextAction(flow, 3).action, 'resume');
  }
  const stopped = deriveWorkflow({ ...ready(), reconstructionJob: { status: 'FAILED_TERMINAL' } });
  assert.equal(stopped.canBuild, true);
  assert.equal(nextAction(stopped, 3).key, 'workflow.retry');
  const cancelled = deriveWorkflow({ ...ready(), reconstructionJob: { status: 'CANCELLED' } });
  assert.equal(cancelled.failed, true);
  assert.equal(cancelled.canBuild, true);
  assert.equal(nextAction(cancelled, 3).key, 'workflow.retry');
});

test('completion is not inferred from stage visits or merely having a candidate', async () => {
  const { deriveWorkflow } = await policy;
  const candidate = { candidate_id: 'candidate-1', result_assessment: { geometry_status: 'OPEN_SURFACE' } };
  const flow = deriveWorkflow({ ...ready(), candidate });
  assert.deepEqual(flow.completed, [true, true, true, false]);
  assert.equal(flow.recommendedStage, 4);
  const approved = deriveWorkflow({ ...ready(), candidate: { ...candidate, result_assessment: { user_confirmed: true } } });
  assert.equal(approved.completed[3], true);
});

test('unverified capability yields an actionable explanation rather than building', async () => {
  const { deriveWorkflow, nextAction } = await policy;
  for (const capability of [false, null]) {
    const flow = deriveWorkflow({ ...ready(), cadReconstructionAvailable: capability });
    assert.equal(flow.canBuild, false);
    assert.equal(nextAction(flow, 3).action, 'capability');
  }
});
