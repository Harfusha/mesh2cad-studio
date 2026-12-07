import assert from 'node:assert/strict';
import test from 'node:test';
import { getControlAvailability, type ControlAvailabilityInput } from '../web/app/control-availability.mts';
import { studioElementIdsByTag } from '../web/app/studio-element-accessor.mts';

const ready: ControlAvailabilityInput = {
  hasProject: true,
  hasAsset: true,
  derivedAsset: false,
  calibratedAsset: true,
  hasFrame: false,
  hasProposal: true,
  hasCandidate: true,
  candidateSelected: true,
  editableCandidate: true,
  openSurfaceCandidate: false,
  hasDesignProposal: true,
  designCollision: false,
  compilerBuildPending: false,
  scriptBuildPending: false,
  candidateHasScript: true,
  candidateHasMeshScript: false,
};

test('every disabled-control id resolves to a typed button', () => {
  const buttonIds: readonly string[] = studioElementIdsByTag.button;
  for (const id of Object.keys(getControlAvailability(ready).disabled)) assert.ok(buttonIds.includes(id), id);
});

test('enables supported actions for a calibrated project with editable outputs', () => {
  const result = getControlAvailability(ready);
  for (const id of [
    'upload', 'scan-view-load', 'frame-register', 'analyze', 'build', 'rebuild',
    'da-propose', 'da-build', 'cad-view-load', 'cad-dxf-export', 'metrology-cert-view',
    'const-add', 'const-list', 'const-solve', 'compiler-build', 'hub-compile-script',
  ]) assert.equal(result.disabled[id], false, id);
  assert.equal(result.scriptEditorReadOnly, false);
});

test('blocks calibrated re-registration, collisions, and export of open surfaces', () => {
  const result = getControlAvailability({
    ...ready,
    hasFrame: true,
    designCollision: true,
    openSurfaceCandidate: true,
  });
  assert.equal(result.disabled['calibrate'], true);
  assert.equal(result.disabled['frame-register'], true);
  assert.equal(result.disabled['da-build'], true);
  assert.equal(result.disabled['cad-dxf-export'], true);
  assert.equal(result.disabled['metrology-cert-view'], true);
});

test('disables project and source actions without project or with derived asset', () => {
  const result = getControlAvailability({
    ...ready,
    hasProject: false,
    derivedAsset: true,
    candidateSelected: false,
    scriptBuildPending: true,
  });
  assert.equal(result.disabled['upload'], true);
  assert.equal(result.disabled['frame-load'], true);
  assert.equal(result.disabled['analyze'], true);
  assert.equal(result.disabled['load-candidate'], true);
  assert.equal(result.disabled['hub-compile-script'], true);
  assert.equal(result.scriptEditorReadOnly, true);
});

test('requires a stored python artifact for script compilation', () => {
  const result = getControlAvailability({ ...ready, candidateHasScript: false });
  assert.equal(result.disabled['hub-compile-script'], true);
  assert.equal(getControlAvailability({ ...ready, candidateHasMeshScript: true }).disabled['hub-compile-script'], true);
});
