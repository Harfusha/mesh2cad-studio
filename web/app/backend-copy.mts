import { t } from './i18n.mjs';

// Maps protocol identifiers, never arbitrary backend prose.
type CodeMap = Readonly<Record<string, string>>;

const questionKeys = Object.freeze({
  PHOTO: 'backend.question.photo', PHOTO_PAIR: 'backend.question.photoPair', DIMENSION: 'backend.question.dimension',
  MARKER: 'backend.question.scale', KNOWN_SCALE: 'backend.question.scale', CALIBRATION: 'backend.question.scale',
  FERRET_SCAN: 'backend.question.scan', FERRET_PATCH: 'backend.question.scan', QUEST_VIEW: 'backend.question.quest',
  PART_FLIP: 'backend.question.flip', DISASSEMBLY: 'backend.question.disassembly',
} satisfies Record<string, string>);

const poseKeys = Object.freeze({
  READY_FOR_REVIEW: 'backend.photo.ready', LOW_CONFIDENCE: 'backend.photo.lowConfidence',
  NEEDS_MORE_CORRESPONDENCES: 'backend.photo.morePoints', NEEDS_CORRESPONDENCES: 'backend.photo.morePoints',
  ASSET_HAS_NO_PHOTO_CORRESPONDENCES: 'backend.photo.morePoints', NEEDS_NONPLANAR_POINTS: 'backend.photo.nonplanar',
  NEEDS_ASSET_SELECTION: 'backend.photo.asset', NEEDS_ASSET_LINK: 'backend.photo.asset',
  NEEDS_CONFIRMED_REGISTRATION: 'backend.photo.registration', INVALID_CONFIRMED_REGISTRATION: 'backend.photo.registrationStale',
  REGISTRATION_CALIBRATION_UNBOUND: 'backend.photo.registrationStale', STALE_REGISTERED_SCAN_CALIBRATION: 'backend.photo.registrationStale',
  PHOTO_ASSETS_OUTSIDE_REGISTRATION: 'backend.photo.outsideRegistration', STALE_SCAN_CALIBRATION: 'backend.photo.staleScale',
  CONFLICTING_CORRESPONDENCES: 'backend.photo.conflicting', TOO_MANY_CORRESPONDENCES: 'backend.photo.tooMany',
  PHOTO_ASSET_SCALE_UNVERIFIED: 'backend.photo.unverifiedScale',
} satisfies Record<string, string>);

const projectionKeys = Object.freeze({
  READY_FOR_REVIEW: 'backend.projection.ready', NEEDS_POSE_REVIEW: 'backend.projection.pose',
  NEEDS_POSE_CONFIRMATION: 'backend.projection.pose', NEEDS_ASSET_BINDING: 'backend.projection.binding',
  NEEDS_SURFACE: 'backend.projection.surface', PHOTO_NEAR_PLANE_CLIPPING_REQUIRED: 'backend.projection.nearPlane',
  PHOTO_ROI_INTERSECTION_BUDGET_EXCEEDED: 'backend.projection.complex', PHOTO_ROI_PRECHECK_BUDGET_EXCEEDED: 'backend.projection.complex',
  PHOTO_VISIBILITY_RASTER_BUDGET_EXCEEDED: 'backend.projection.complex', PHOTO_MASK_RLE_LIMIT_EXCEEDED: 'backend.projection.complex',
} satisfies Record<string, string>);

const reviewKeys: CodeMap = Object.freeze({
  MORE_CORRESPONDENCES: 'backend.photoReview.morePoints', LOW_IMAGE_COVERAGE: 'backend.photoReview.coverage',
  AMBIGUOUS_PROJECTION: 'backend.photoReview.ambiguous', CORRESPONDENCE_OUTLIERS: 'backend.photoReview.outliers',
  LENS_CALIBRATION_MISSING: 'backend.photoReview.lens',
} satisfies Record<string, string>);

const cleaningKeys: CodeMap = Object.freeze({
  INVALID_CALIBRATION: 'backend.cleaning.scale', SCALE_UNKNOWN: 'backend.cleaning.scale', CALIBRATION_REQUIRED: 'backend.cleaning.scale',
  CALIBRATION_MISSING: 'backend.cleaning.scale', CALIBRATION_CHANGED: 'backend.cleaning.scaleChanged',
  AMBIGUOUS_REGISTRATION: 'backend.cleaning.alignment', AMBIGUOUS_ALIGNMENT: 'backend.cleaning.alignment', WEAK_REGISTRATION: 'backend.cleaning.alignment',
  AMBIGUOUS_OVERLAP: 'backend.cleaning.overlap', MESH_OVERLAP_AMBIGUOUS: 'backend.cleaning.overlap',
  ALL_MATCHES_PROTECTED: 'backend.cleaning.protected', INSUFFICIENT_UNPROTECTED_POINTS: 'backend.cleaning.protected',
  REMOVAL_MASK_TOO_LARGE: 'backend.cleaning.removalLarge', CUT_REMOVES_ALL_FACES: 'backend.cleaning.removalLarge',
  NO_OUTLIERS_DETECTED: 'backend.cleaning.noOutliers', INSUFFICIENT_EVIDENCE: 'backend.cleaning.evidence',
  NO_SURFACE_SUPPORT: 'backend.cleaning.evidence', SURFACE_TOPOLOGY_REQUIRED: 'backend.cleaning.evidence',
  CONFLICTING_USER_SELECTION: 'backend.cleaning.conflict', NO_FACE_FULLY_SELECTED: 'backend.cleaning.noFaces', NO_FACES_SELECTED: 'backend.cleaning.noFaces',
  SYMMETRY_EVIDENCE_WEAK: 'backend.cleaning.symmetry', CROSS_SYMMETRY_WEAK: 'backend.cleaning.symmetry',
  UNRELIABLE_HALF: 'backend.cleaning.half', ALL_COMPLETION_EXCLUDED: 'backend.cleaning.excluded',
  NO_MISSING_SURFACE: 'backend.cleaning.noMissing', NO_SUPPORTED_MISSING_FACES: 'backend.cleaning.noMissing',
  MESH_REVIEW_TOO_COMPLEX: 'backend.cleaning.complex', AXIS_AMBIGUOUS: 'backend.cleaning.axis',
  FOUR_SECTOR_IMBALANCE: 'backend.cleaning.imbalance', FOUR_QUADRANT_IMBALANCE: 'backend.cleaning.imbalance',
  ROTATIONAL_INTENT_UNCLEAR: 'backend.cleaning.rotation', AUTO_FIT_HIDES_MISSING_SECTORS: 'backend.cleaning.autoFit',
  SIMPLIFICATION_DEVIATION_TOO_HIGH: 'backend.cleaning.deviation', MESH_REQUIRED: 'backend.cleaning.mesh',
  NONMANIFOLD_MESH: 'backend.cleaning.nonmanifold', USER_CONFIRMATION_REQUIRED: 'backend.cleaning.review', USER_SELECTION_REVIEW: 'backend.cleaning.review',
} satisfies Record<string, string>);

type DataRecord = Record<string, unknown>;

function isRecord(value: unknown): value is DataRecord {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function lookup(map: CodeMap, code: unknown, fallback: string): string {
  return t(typeof code === 'string' && Object.hasOwn(map, code) ? map[code] ?? fallback : fallback);
}

export function questionPrompt(question: unknown): string {
  const options = isRecord(question) && isRecord(question['options']) ? question['options'] : {};
  if (options['field'] === 'surface_topology') return t('backend.question.surface');
  return lookup(questionKeys, options['accepted_input_kind'], 'backend.question.fallback');
}

export function questionReason(question: unknown): string {
  const options = isRecord(question) && isRecord(question['options']) ? question['options'] : {};
  const kind = options['accepted_input_kind'];
  if (kind === 'MARKER' || kind === 'KNOWN_SCALE' || kind === 'CALIBRATION') return t('backend.question.reason.scale');
  if (kind === 'DIMENSION') return t('backend.question.reason.dimension');
  if (typeof kind === 'string' && Object.hasOwn(questionKeys, kind)) return t('backend.question.reason.capture');
  return t('backend.question.reason.generic');
}

export function photoPoseTitle(result: unknown): string {
  return lookup(poseKeys, isRecord(result) ? result['status'] : undefined, 'backend.photo.failed');
}

export function photoProjectionTitle(result: unknown): string {
  const status = isRecord(result) ? result['status'] : undefined;
  if (typeof status === 'string' && Object.hasOwn(poseKeys, status) && status !== 'READY_FOR_REVIEW') return photoPoseTitle(result);
  return lookup(projectionKeys, status, 'backend.projection.failed');
}

export function photoReviewHints(result: unknown): string[] {
  const record = isRecord(result) ? result : {};
  const codes: unknown[] = Array.isArray(record['review_reason_codes']) ? record['review_reason_codes'] : [];
  const keys = [...new Set(codes.flatMap(code => typeof code === 'string' && Object.hasOwn(reviewKeys, code) ? [reviewKeys[code]!] : []))];
  if (!keys.length && record['calibration_status'] === 'REVIEW_ONLY') keys.push(reviewKeys['LENS_CALIBRATION_MISSING']!);
  const reasons = record['review_reasons'];
  if (!keys.length && (Array.isArray(reasons) && reasons.length > 0 || typeof reasons === 'string' && reasons.length > 0)) {
    keys.push('backend.photoReview.generic');
  }
  return keys.map(key => t(key));
}

export function cleaningGuidance(result: unknown, { boundary = false }: { boundary?: boolean } = {}): string {
  const record = isRecord(result) ? result : {};
  const meshReview = isRecord(record['mesh_review']) ? record['mesh_review'] : {};
  const code = record['reason'] || meshReview['reason'] || record['code'];
  if (typeof code === 'string' && Object.hasOwn(cleaningKeys, code)) return t(cleaningKeys[code] ?? 'backend.cleaning.fallback');
  return t(boundary ? 'backend.cleaning.boundary' : 'backend.cleaning.fallback');
}

export const backendCopyKeys: readonly string[] = Object.freeze([...new Set([
  ...Object.values(questionKeys), ...Object.values(poseKeys), ...Object.values(projectionKeys),
  ...Object.values(reviewKeys), ...Object.values(cleaningKeys),
])]);
