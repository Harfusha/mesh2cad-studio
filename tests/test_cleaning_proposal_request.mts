import assert from 'node:assert/strict';
import test from 'node:test';
import { buildCleaningProposalRequest, type CleaningProposalInput } from '../web/app/cleaning-proposal-request.mts';

const common = { projectId: 'project-a', expectedRevision: 7 };
const error = (key: string) => new Error(key);

test('builds outlier proposal and protects kept regions', () => {
  const result = buildCleaningProposalRequest({ ...common, kind: 'outlier', assetId: 'scan-a', neighbors: 12, stdRatio: 1.5, protectedRegions: ['keep-a'] }, error);
  assert.deepEqual(result, {
    path: '/projects/project-a/scan-cleaning/outliers/preview', kind: 'STATISTICAL_OUTLIER_REMOVAL',
    payload: { asset_id: 'scan-a', expected_revision: 7, nb_neighbors: 12, std_ratio: 1.5, protected_regions: ['keep-a'] },
  });
});

test('validates manual cut and creates point and normal vectors', () => {
  const input: CleaningProposalInput = {
    ...common, kind: 'manual', assetId: 'scan-a', fields: ['1', '2', '3', '0', '0', '1'], margin: 0.2, removedSide: -1, excludedRegions: [],
  };
  assert.deepEqual(buildCleaningProposalRequest(input, error), {
    path: '/projects/project-a/scan-cleaning/manual-cut/propose', kind: 'MANUAL_FIXTURE_CUT',
    payload: { asset_id: 'scan-a', expected_revision: 7, point: [1, 2, 3], normal: [0, 0, 1], removed_side: -1, margin: 0.2, excluded_regions: [] },
  });
  assert.throws(() => buildCleaningProposalRequest({ ...input, fields: ['', '2', '3', '0', '0', '1'] }, error), /select-boundary/);
});

test('requires original raw scan and removal strokes for region proposal', () => {
  const input: CleaningProposalInput = {
    ...common, kind: 'region', assetId: 'scan-a', sourceAssetId: 'scan-a', originalRaw: true, sourceSha256: 'sha',
    removeStrokes: [{ point: [1, 2, 3] }], keepStrokes: [],
  };
  assert.equal(buildCleaningProposalRequest(input, error).kind, 'MANUAL_FIXTURE_REGION');
  assert.throws(() => buildCleaningProposalRequest({ ...input, originalRaw: false }, error), /original-scan/);
  assert.throws(() => buildCleaningProposalRequest({ ...input, removeStrokes: [] }, error), /removal-location/);
});

test('rejects same fixture and part scan', () => {
  const input: CleaningProposalInput = { ...common, kind: 'fixture', partAssetId: 'scan-a', fixtureAssetId: 'scan-a', excludedRegions: [] };
  assert.throws(() => buildCleaningProposalRequest(input, error), /two-different-scans/);
});

test('builds symmetry proposal with mode and gizmo', () => {
  assert.deepEqual(buildCleaningProposalRequest({
    ...common, kind: 'symmetry', assetId: 'scan-a', mode: 'MIRROR_PLANE', gizmo: 'plane-a', excludedRegions: [],
  }, error), {
    path: '/projects/project-a/scan-cleaning/symmetry/propose', kind: 'MIRROR_PLANE',
    payload: { asset_id: 'scan-a', mode: 'MIRROR_PLANE', expected_revision: 7, gizmo: 'plane-a', excluded_regions: [] },
  });
});
