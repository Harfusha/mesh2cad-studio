type Point3 = readonly [number, number, number];
type VectorRotation = (vector: readonly number[], rotation: Point3) => readonly number[];

interface CommonInput {
  projectId: string;
  workflowId: string;
  expectedRevision: number;
  excludedRegions: readonly unknown[];
}

export type CleaningResumeInput = CommonInput & (
  | { kind: 'FIXTURE_REMOVAL' }
  | { kind: 'MANUAL_FIXTURE_CUT'; fields: readonly string[] }
  | { kind: 'MANUAL_FIXTURE_REGION'; removeStrokes: readonly unknown[]; keepStrokes: readonly unknown[] }
  | { kind: 'MIRROR_PLANE'; fields: readonly string[] }
  | { kind: 'MIRROR_CROSS'; axisOrigin: Point3 | undefined; normals: readonly [Point3, Point3] | undefined; translation: Point3; rotation: Point3 }
  | { kind: 'ROTATIONAL_AXIS'; axisOrigin: Point3 | undefined; axisDirection: Point3 | undefined; translation: Point3; rotation: Point3 }
);

type CleaningResumeError = 'select-boundary' | 'cut-plane' | 'removal-location' | 'plane-point-normal' | 'cross-unavailable' | 'axis-unavailable';

export interface CleaningResumeRequest {
  path: string;
  payload: Record<string, unknown>;
}

export function buildCleaningResumeRequest(
  input: CleaningResumeInput,
  createError: (key: CleaningResumeError) => Error,
  rotateVector: VectorRotation,
): CleaningResumeRequest {
  const payload: Record<string, unknown> = {
    expected_revision: input.expectedRevision,
    excluded_regions: input.excludedRegions,
  };
  if (input.kind === 'MANUAL_FIXTURE_CUT') {
    if (input.fields.length !== 6 || input.fields.some(value => value === '')) throw createError('select-boundary');
    const values = input.fields.map(Number);
    if (!values.every(Number.isFinite)) throw createError('cut-plane');
    payload['plane_point'] = values.slice(0, 3);
    payload['plane_normal'] = values.slice(3);
  } else if (input.kind === 'MANUAL_FIXTURE_REGION') {
    payload['remove_strokes'] = input.removeStrokes;
    payload['keep_strokes'] = input.keepStrokes;
    if (!input.removeStrokes.length) throw createError('removal-location');
  } else if (input.kind === 'MIRROR_PLANE') {
    const values = input.fields.map(Number);
    if (values.length !== 6 || !values.every(Number.isFinite)) throw createError('plane-point-normal');
    payload['plane_point'] = values.slice(0, 3);
    payload['plane_normal'] = values.slice(3);
  } else if (input.kind === 'MIRROR_CROSS') {
    if (!input.axisOrigin || !input.normals) throw createError('cross-unavailable');
    payload['cross_origin'] = input.axisOrigin.map((value, index) => value + (input.translation[index] ?? 0));
    payload['normal_u'] = rotateVector(input.normals[0], input.rotation);
    payload['normal_v'] = rotateVector(input.normals[1], input.rotation);
  } else if (input.kind === 'ROTATIONAL_AXIS') {
    if (!input.axisOrigin || !input.axisDirection) throw createError('axis-unavailable');
    payload['axis_origin'] = input.axisOrigin.map((value, index) => value + (input.translation[index] ?? 0));
    payload['axis_direction'] = rotateVector(input.axisDirection, input.rotation);
  }
  return { path: `/projects/${input.projectId}/scan-cleaning/${input.workflowId}/resume`, payload };
}
