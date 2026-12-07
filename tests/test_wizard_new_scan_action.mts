import assert from 'node:assert/strict';
import test from 'node:test';
import { createWizardNewScanAction } from '../web/dist/app/wizard-new-scan-action.mjs';

function fixture() {
  let projectId: string | undefined = 'project-1';
  let selectionGeneration = 2;
  let savedGeneration = 4;
  const steps: number[] = [];
  const reads: string[] = [];
  const scans: string[][] = [];
  const visibility: boolean[] = [];
  let clearCount = 0;
  let disableCount = 0;
  let response: unknown = [];
  let onRead: (() => void) | undefined;
  const action = createWizardNewScanAction({
    projectId: () => projectId,
    selectionGeneration: () => selectionGeneration,
    savedGeneration: () => savedGeneration,
    currentProjectId: () => projectId,
    setWizardStep: step => steps.push(step),
    clearFile: () => { clearCount++; },
    readAssets: async id => { reads.push(id); onRead?.(); return response; },
    setScans: assets => scans.push(assets.map(asset => asset.asset_id)),
    showSavedScans: visible => visibility.push(visible),
    disableOpenScan: () => { disableCount++; },
  });
  return {
    action, steps, reads, scans, visibility,
    state: () => ({ clearCount, disableCount }),
    setResponse(value: unknown) { response = value; },
    setProjectId(value: string | undefined) { projectId = value; },
    changeSelectionDuringRead() { onRead = () => { selectionGeneration++; }; },
  };
}

test('new scan clears upload input and fills saved scans for current project', async () => {
  const state = fixture();
  state.setResponse([{ asset_id: 'scan-1', original_name: 'part.ply', calibrated: false }]);
  await state.action();
  assert.deepEqual(state.steps, [1]);
  assert.deepEqual(state.reads, ['project-1']);
  assert.deepEqual(state.scans, [['scan-1']]);
  assert.deepEqual(state.visibility, [true]);
  assert.deepEqual(state.state(), { clearCount: 1, disableCount: 1 });
});

test('new scan skips request without project and discards stale response', async () => {
  const empty = fixture();
  empty.setProjectId(undefined);
  await empty.action();
  assert.deepEqual(empty.steps, [1]);
  assert.deepEqual(empty.reads, []);
  assert.deepEqual(empty.state(), { clearCount: 1, disableCount: 0 });

  const stale = fixture();
  stale.setResponse([{ asset_id: 'scan-1', original_name: 'part.ply', calibrated: false }]);
  stale.changeSelectionDuringRead();
  await stale.action();
  assert.deepEqual(stale.scans, []);
  assert.deepEqual(stale.visibility, []);
});

test('new scan rejects malformed project asset data', async () => {
  const state = fixture();
  state.setResponse([{ asset_id: 'scan-1' }]);
  await assert.rejects(state.action(), /Project asset response is missing required fields/);
  assert.deepEqual(state.scans, []);
});
