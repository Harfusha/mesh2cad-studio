import assert from 'node:assert/strict';
import test from 'node:test';
import { createCalibrationActions } from '../web/dist/app/calibration-actions.mjs';

function fixture() {
  const values = new Map<string, string>([
    ['scale', '2.5'], ['reference', 'caliper 1'],
    ['calibration-references', 'ref-A, 10, 25, 0.1\nref-B, 20, 50, 0.2\nref-C, 30, 75, 0.3'],
  ]);
  const confirmed = new Map([['cal-confirm', true], ['cal-multi-confirm', true]]);
  const reports = new Map<string, string>();
  const messages: string[] = [];
  const calls: unknown[][] = [];
  const responses: unknown[] = [];
  let projectId = 'project-1';
  let assetId: string | null = 'scan-1';
  let generation = 2;
  let revision = 4;
  let calibrated = false;
  let invalidatedAsset: string | null = null;
  let controlsUpdated = 0;
  let referencesRefreshed = 0;
  const actions = createCalibrationActions({
    projectId: () => projectId,
    assetId: () => assetId,
    projectGeneration: () => generation,
    value: id => values.get(id) ?? '',
    confirmed: id => confirmed.get(id) ?? false,
    clearConfirmation: id => confirmed.set(id, false),
    revision: () => revision,
    updateRevision: value => { revision = value; },
    markAssetCalibrated: id => { if (assetId === id) calibrated = true; },
    invalidateSymmetry: id => { invalidatedAsset = id; },
    refreshControls: () => { controlsUpdated++; },
    refreshReferencePhotos: async () => { referencesRefreshed++; },
    api: async (path, method, body) => {
      calls.push([path, method, body]);
      const response = responses.shift();
      if (projectId === 'switch-on-response') {
        projectId = 'project-2';
        assetId = 'scan-2';
        generation++;
      }
      return response;
    },
    bindReport: render => { reports.set('calibration-report', render()); },
    translate: (key: string, values?: Record<string, string | number>) => `${key}:${JSON.stringify(values ?? {})}`,
    report: render => messages.push(render()),
    localizedError: render => new Error(render()),
  });
  return {
    actions, values, confirmed, reports, messages, calls, responses,
    state: () => ({ projectId, assetId, generation, revision, calibrated, invalidatedAsset, controlsUpdated, referencesRefreshed }),
    setProjectId(value: string) { projectId = value; },
    setAssetId(value: string | null) { assetId = value; },
  };
}

test('single calibration requires explicit confirmation and applies measured scale', async () => {
  const state = fixture();
  state.confirmed.set('cal-confirm', false);
  await assert.rejects(state.actions.calibrate(), /scale.requires.explicit.confirmation/);
  state.confirmed.set('cal-confirm', true);
  state.responses.push({ status: 'USER_CONFIRMED', revision: 5 });
  await state.actions.calibrate();
  assert.deepEqual(state.calls, [['/projects/project-1/calibrate', 'POST', {
    expected_revision: 4, asset_id: 'scan-1', scale_mm_per_source_unit: 2.5,
    reference_id: 'caliper 1', user_confirmed: true,
  }]]);
  assert.deepEqual(state.state(), {
    projectId: 'project-1', assetId: 'scan-1', generation: 2, revision: 5, calibrated: true,
    invalidatedAsset: 'scan-1', controlsUpdated: 1, referencesRefreshed: 1,
  });
  assert.equal(state.confirmed.get('cal-confirm'), false);
});

test('completed calibration does not update a different selection', async () => {
  const state = fixture();
  state.setProjectId('switch-on-response');
  state.responses.push({ status: 'USER_CONFIRMED', revision: 5 });
  await state.actions.calibrate();
  assert.deepEqual(state.calls[0]?.[0], '/projects/switch-on-response/calibrate');
  assert.equal(state.state().revision, 4);
  assert.equal(state.state().calibrated, false);
  assert.equal(state.state().invalidatedAsset, null);
  assert.equal(state.state().projectId, 'project-2');
});

test('multi-reference calibration validates rows and sends parsed uncertainty values', async () => {
  const state = fixture();
  state.values.set('calibration-references', 'a,10,25,0.1\nb,20,50,0.2');
  await assert.rejects(state.actions.calibrateMultiple(), /between.3.and.12/);
  state.values.set('calibration-references', 'a,10,25,0.1\nb,20,50,0.2\nc,30,75,0.3');
  state.responses.push({
    status: 'USER_CONFIRMED', method: 'WEIGHTED_MULTI_DISTANCE_V1', revision: 5, scale_mm_per_source_unit: 2.5,
  });
  await state.actions.calibrateMultiple();
  assert.deepEqual(state.calls[0], ['/projects/project-1/calibrate/references', 'POST', {
    expected_revision: 4, asset_id: 'scan-1', reference_id: 'caliper 1', user_confirmed: true,
    references: [
      { reference_id: 'a', scan_distance: 10, physical_distance_mm: 25, sigma_mm: 0.1 },
      { reference_id: 'b', scan_distance: 20, physical_distance_mm: 50, sigma_mm: 0.2 },
      { reference_id: 'c', scan_distance: 30, physical_distance_mm: 75, sigma_mm: 0.3 },
    ],
  }]);
  assert.equal(state.state().revision, 5);
  assert.equal(state.confirmed.get('cal-multi-confirm'), false);
});

test('multi-reference calibration rejects malformed or non-positive measurements', async () => {
  const state = fixture();
  state.values.set('calibration-references', 'a,10,20,0\nb,20,40,0.1\nc,30,60,0.1');
  await assert.rejects(state.actions.calibrateMultiple(), /invalid.distance.or.sigma/);
  state.values.set('calibration-references', 'a,10,20,0.1\nb,20,40,0.1\nc,30,nope,0.1');
  await assert.rejects(state.actions.calibrateMultiple(), /invalid.distance.or.sigma/);
  assert.equal(state.calls.length, 0);
});

test('saved calibration loads into the report', async () => {
  const state = fixture();
  state.responses.push({ asset_id: 'scan-1', scale_mm_per_source_unit: 2.5 });
  await state.actions.load();
  assert.deepEqual(state.calls, [['/projects/project-1/calibration/scan-1', undefined, undefined]]);
  assert.match(state.reports.get('calibration-report') ?? '', /scan-1/);
  assert.match(state.messages[0] ?? '', /saved.calibration.evidence.loaded/);
});

test('rejects a malformed calibration revision before changing selected state', async () => {
  const state = fixture();
  state.responses.push({ status: 'USER_CONFIRMED', revision: '5' });

  await assert.rejects(state.actions.calibrate(), /calibration response is invalid/i);
  assert.equal(state.state().revision, 4);
  assert.equal(state.state().calibrated, false);
  assert.equal(state.state().referencesRefreshed, 0);
});

test('rejects a malformed multi-reference scale response before changing selected state', async () => {
  const state = fixture();
  state.responses.push({
    status: 'USER_CONFIRMED', method: 'WEIGHTED_MULTI_DISTANCE_V1', revision: 5, scale_mm_per_source_unit: Number.NaN,
  });

  await assert.rejects(state.actions.calibrateMultiple(), /calibration response is invalid/i);
  assert.equal(state.state().revision, 4);
  assert.equal(state.state().calibrated, false);
  assert.equal(state.state().referencesRefreshed, 0);
});


test('multiple references require an explicit confirmation acknowledgment', async () => {
  const state = fixture();
  for (const response of [
    { revision: 5, scale_mm_per_source_unit: 2.5, method: 'WEIGHTED_MULTI_DISTANCE_V1' },
    { revision: 5, scale_mm_per_source_unit: 2.5, method: 'WEIGHTED_MULTI_DISTANCE_V1', status: 'PENDING' },
    { revision: 5, scale_mm_per_source_unit: 2.5, method: 'USER_DIRECT_SCALE', status: 'USER_CONFIRMED' },
  ]) {
    state.responses.push(response);
    await assert.rejects(state.actions.calibrateMultiple(), /calibration response is invalid/i);
    assert.equal(state.state().revision, 4);
    assert.equal(state.state().calibrated, false);
    assert.equal(state.confirmed.get('cal-multi-confirm'), true);
    assert.deepEqual(state.messages, []);
  }
});
