import assert from 'node:assert/strict';
import test from 'node:test';
import { buildCleaningResumeRequest, type CleaningResumeInput } from '../web/app/cleaning-resume-request.mts';

const common = { projectId: 'project-a', workflowId: 'workflow-a', expectedRevision: 9, excludedRegions: ['exclude-a'] };
const error = (key: string) => new Error(key);
const rotate = (vector: readonly number[], rotation: readonly number[]) => [...vector, ...rotation];

test('fixture adjustment updates only revision and excluded regions', () => {
  assert.deepEqual(buildCleaningResumeRequest({ ...common, kind: 'FIXTURE_REMOVAL' }, error, rotate), {
    path: '/projects/project-a/scan-cleaning/workflow-a/resume',
    payload: { expected_revision: 9, excluded_regions: ['exclude-a'] },
  });
});

test('manual cut requires six finite plane values', () => {
  const input: CleaningResumeInput = { ...common, kind: 'MANUAL_FIXTURE_CUT', fields: ['1', '2', '3', '0', '0', '1'] };
  assert.deepEqual(buildCleaningResumeRequest(input, error, rotate).payload, {
    expected_revision: 9, excluded_regions: ['exclude-a'], plane_point: [1, 2, 3], plane_normal: [0, 0, 1],
  });
  assert.throws(() => buildCleaningResumeRequest({ ...input, fields: ['1', '2', '3', '0', '', '1'] }, error, rotate), /select-boundary/);
});

test('region adjustment requires removal stroke', () => {
  const input: CleaningResumeInput = { ...common, kind: 'MANUAL_FIXTURE_REGION', removeStrokes: [{ point: [1, 2, 3] }], keepStrokes: [] };
  assert.deepEqual(buildCleaningResumeRequest(input, error, rotate).payload, {
    expected_revision: 9, excluded_regions: ['exclude-a'], remove_strokes: input.removeStrokes, keep_strokes: [],
  });
  assert.throws(() => buildCleaningResumeRequest({ ...input, removeStrokes: [] }, error, rotate), /removal-location/);
});

test('mirror plane adjustment requires finite point and normal', () => {
  const input: CleaningResumeInput = { ...common, kind: 'MIRROR_PLANE', fields: ['1', '2', '3', '0', '0', '1'] };
  assert.deepEqual(buildCleaningResumeRequest(input, error, rotate).payload, {
    expected_revision: 9, excluded_regions: ['exclude-a'], plane_point: [1, 2, 3], plane_normal: [0, 0, 1],
  });
  assert.throws(() => buildCleaningResumeRequest({ ...input, fields: ['1', '2', 'x', '0', '0', '1'] }, error, rotate), /plane-point-normal/);
});

test('cross adjustment rotates its frame and translates its origin', () => {
  const input: CleaningResumeInput = {
    ...common, kind: 'MIRROR_CROSS', axisOrigin: [1, 2, 3], normals: [[0, 1, 0], [1, 0, 0]],
    translation: [4, 5, 6], rotation: [7, 8, 9],
  };
  assert.deepEqual(buildCleaningResumeRequest(input, error, rotate).payload, {
    expected_revision: 9, excluded_regions: ['exclude-a'], cross_origin: [5, 7, 9], normal_u: [0, 1, 0, 7, 8, 9], normal_v: [1, 0, 0, 7, 8, 9],
  });
});

test('rotational axis adjustment rotates direction and translates origin', () => {
  const input: CleaningResumeInput = {
    ...common, kind: 'ROTATIONAL_AXIS', axisOrigin: [1, 2, 3], axisDirection: [0, 0, 1], translation: [4, 5, 6], rotation: [7, 8, 9],
  };
  assert.deepEqual(buildCleaningResumeRequest(input, error, rotate).payload, {
    expected_revision: 9, excluded_regions: ['exclude-a'], axis_origin: [5, 7, 9], axis_direction: [0, 0, 1, 7, 8, 9],
  });
});
