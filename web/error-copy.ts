(() => {
interface LocalizationService {
  t(key: string, values?: Record<string, string | number>): string;
  getIntlLocale(): string;
}
type Data = Record<string, unknown>;
type Outcome = { valid: boolean; readonly message: string };
type CandidateCopy = { state: "candidate" | "open_surface"; readonly title: string; readonly description: string };
interface ErrorCopyApi {
  friendlyErrorMessage(error: unknown): string;
  cleaningConfirmationOutcome(result: unknown): Outcome;
  cleaningScoreLabel(score: unknown): string;
  fixtureMeshReviewLabel(review: unknown): string;
  metrologyStatusLabel(metrology: unknown): string;
  candidateResultCopy(candidate: unknown): CandidateCopy;
  candidateSourceAssetId(candidate: unknown, projectAssets?: unknown): string;
  isCompilerCandidate(candidate: unknown): boolean;
  savedCandidateValidation(candidate: unknown): Data | null;
  mergeCandidateValidation(storedValidation: unknown, verifiedValidation: unknown): Data;
  candidateCannotConfirmReason(candidate: unknown): string;
  scaleContextHelp(): string;
  openSurfaceExplanation(): string;
}

const root = globalThis as typeof globalThis & {
  Scan2CADI18n?: LocalizationService;
  Scan2CADErrorCopy?: ErrorCopyApi;
};
const localization = root.Scan2CADI18n;
if (!localization) throw new Error("Scan2CAD localization must load before error copy.");
const { t, getIntlLocale } = localization;

const CODE_MESSAGES: Record<string, string> = {
  get UNSAFE_FILENAME(){return t("error.copy.module.this.filename.is.not.supported.rename.the.file")},
  get UNSUPPORTED_SCAN_TYPE(){return t("error.copy.module.this.file.type.is.not.supported.choose.ply")},
  get FILE_SIZE_LIMIT(){return t("error.copy.module.the.scan.is.too.large.try.exporting.fewer")},
  get EMPTY_SCAN(){return t("error.copy.module.the.file.is.empty.choose.another.scan")},
  get UNAUTHORIZED(){return t("error.copy.module.your.local.session.expired.refresh.the.page.and")},
  get REQUEST_VALIDATION_FAILED(){return t("error.copy.module.some.values.are.invalid.check.them.and.try")},
  get CALIBRATION_CONFIRMATION_REQUIRED(){return t("error.copy.module.confirm.scale.using.a.verified.unit.or.known")},
  get SHARED_SCALE_CONFIRMATION_REQUIRED(){return t("error.copy.module.confirm.shared.scale.before.calibrating.new.scans")},
  get SHARED_SCALE_SOURCE_NOT_CONFIRMED_SCAN(){return t("error.copy.module.only.the.scale.of.an.already.confirmed.scan")},
  get SHARED_SCALE_SOURCE_MUST_BE_DIFFERENT_ASSET(){return t("error.copy.module.choose.a.different.scan.as.the.scale.reference")},
  get APPROXIMATE_REFERENCE_IS_NOT_CALIBRATION(){return t("error.copy.module.an.approximate.dimension.is.not.calibration.use.a")},
  get CALIBRATION_IMMUTABLE_REIMPORT_REQUIRED(){return t("error.copy.module.this.scan.already.has.saved.scale.reupload.the")},
  get CALIBRATION_REFERENCE_CONFLICT(){return t("error.copy.module.the.dimensions.conflict.check.the.references.and.try")},
  get OPEN_SURFACE(){return t("error.copy.module.the.scan.has.open.areas.add.scans.of")},
  get SURFACE_TOPOLOGY_REQUIRED(){return t("error.copy.module.the.scan.contains.only.points.upload.a.surface")},
  get SIMPLIFICATION_DEVIATION_TOO_HIGH(){return t("error.copy.module.estimated.simplification.remains.too.large.at.the.highest")},
  get INVALID_GEOMETRY(){return t("error.copy.module.the.model.could.not.be.verified.as.a")},
  get MISSING_SCALE(){return t("error.copy.module.enter.or.confirm.scan.scale.before.continuing")},
  get UNKNOWN_GEOMETRY(){return t("error.copy.module.the.scan.contains.unknown.or.occluded.areas.the")},
  get UNITS_NOT_DECLARED(){return t("error.copy.module.the.scan.does.not.declare.its.units.choose")},
  get PHOTO_REVIEW_REQUIRED(){return t("error.copy.module.photos.are.visual.references.for.review.an.unconfirmed")},
  get POSE_CONFIRMATION_REQUIRED(){return t("error.copy.module.review.and.confirm.the.camera.position.first")},
  get MODEL_IDENTITY_MISMATCH(){return t("error.copy.module.the.running.ai.server.does.not.provide.the")},
  get COPILOT_FAMILY_UNSUPPORTED(){return t("compiler.editDefinition")},
  get DOWNLOAD_CHECKSUM_MISSING(){return t("error.copy.module.download.stopped.verification.data.is.missing.refresh.the")},
  get DOWNLOAD_CHECKSUM_INVALID(){return t("error.copy.module.download.stopped.file.verification.data.is.invalid.refresh")},
  get DOWNLOAD_CHECKSUM_MISMATCH(){return t("error.copy.module.the.download.does.not.match.the.saved.output")},
  get DOWNLOAD_CHECK_UNAVAILABLE(){return t("error.copy.module.this.browser.cannot.verify.the.file.safely.refresh")},
};
const SIMPLIFICATION_GUARD_COPY: Record<string, string> = {
  BOUNDARY_GEOMETRY_CHANGED: "error.simplification.boundary",
  MESH_TOPOLOGY_CHANGED: "error.simplification.topology",
  COMPONENT_GAP_CLOSED: "error.simplification.gap",
};

function record(value: unknown): Data {
  return typeof value === "object" && value !== null && !Array.isArray(value) ? value as Data : {};
}
function own(value: Data, key: string): boolean { return Object.prototype.hasOwnProperty.call(value, key); }
function isInteger(value: unknown): value is number { return typeof value === "number" && Number.isInteger(value); }

function errorCode(error: Data): string {
  const data = record(error["data"]);
  const errorDetail = record(data["error"]);
  const detail = record(data["detail"]);
  const candidates: unknown[] = [error["code"], errorDetail["code"], detail["code"], data["code"], data["detail"], data["error"]];
  for (const value of candidates) {
    if (typeof value === "string" && /^[A-Z][A-Z0-9_]{1,100}$/.test(value)) return value;
  }
  return "";
}

function friendlyErrorMessage(errorValue: unknown): string {
  const error = record(errorValue);
  if (error["name"] === "TimeoutError") return t("copy.network.timeout");
  const code = errorCode(error);
  const data = record(error["data"]);
  const detailValue = data["detail"];
  const detail = record(detailValue);
  const reason = detail["validation_reason"];
  if (code === "SIMPLIFICATION_DEVIATION_TOO_HIGH" && typeof reason === "string" && own(SIMPLIFICATION_GUARD_COPY, reason)) {
    return t(SIMPLIFICATION_GUARD_COPY[reason]!);
  }
  if (own(CODE_MESSAGES, code)) return CODE_MESSAGES[code]!;
  if (typeof detailValue === "string" && /Smart reconstruction requires PyTorch/i.test(detailValue)) {
    return t("error.copy.friendlyErrorMessage.model.creation.is.unavailable.the.scan.remains.safely");
  }
  const status = Number(error["status"] || 0);
  if (status === 401) return CODE_MESSAGES["UNAUTHORIZED"]!;
  if (status === 409) return t("error.copy.friendlyErrorMessage.the.project.changed.refresh.its.data.and.try");
  if (status === 413) return CODE_MESSAGES["FILE_SIZE_LIMIT"]!;
  if (status === 422) return t("error.copy.friendlyErrorMessage.the.file.could.not.be.read.check.that");
  if (status >= 500) return t("error.copy.friendlyErrorMessage.processing.failed.please.try.again");
  const message = String(error["message"] || errorValue || "").trim();
  if (/failed to fetch|networkerror|load failed/i.test(message)) {
    return t("error.copy.friendlyErrorMessage.connection.to.the.local.server.was.interrupted.check");
  }
  if (message && !/^(?:HTTP\s+\d|\{.*\}|[A-Z][A-Z0-9_]{2,})/.test(message)) return message;
  return t("app.run.this.step.could.not.be.completed.please.try");
}

function cleaningConfirmationOutcome(resultValue: unknown): Outcome {
  const result = record(resultValue);
  const validation = record(result["validation"]);
  const artifacts = record(result["artifacts"]);
  const step = record(artifacts["model.step"]);
  const status = validation["status"];
  const verified = status === "VALID" || (status === "OPEN_SURFACE" &&
    (validation["brep_valid"] === true || validation["step_roundtrip_valid"] === true));
  const valid = result["status"] === "REVIEW_REQUIRED" && !!result["candidate_id"] && verified && !!step["id"];
  if (valid && status === "OPEN_SURFACE") return { valid: true,
    get message(){return t("error.copy.cleaningConfirmationOutcome.the.candidate.is.an.open.surface.not.a")}};
  if (valid) return { valid: true,
    get message(){return t("error.copy.cleaningConfirmationOutcome.the.new.candidate.passed.geometry.checks.occluded.areas")}};
  if (result["reason"] === "SURFACE_TOPOLOGY_REQUIRED") return { valid: false,
    get message(){return t("error.copy.cleaningConfirmationOutcome.the.model.cannot.be.created.safely.yet.add")}};
  const reason = result["reason"];
  return { valid: false, get message(){return typeof reason === "string" && own(CODE_MESSAGES, reason)
    ? CODE_MESSAGES[reason]! : t("error.copy.cleaningConfirmationOutcome.the.model.could.not.be.verified.safely.review")}};
}

function cleaningScoreLabel(score: unknown): string {
  return typeof score === "number" && Number.isFinite(score) && score >= 0 && score <= 1
    ? t("error.copy.cleaningScoreLabel.approximate.match.score", { p1: Math.round(score * 100) })
    : t("error.copy.cleaningScoreLabel.approximate.match.score.unknown");
}

function metrologyStatusLabel(metrologyValue: unknown): string {
  const metrology = record(metrologyValue);
  const grade = metrology["metrological_grade"];
  if (metrology["calibrated"] === true && metrology["certified"] === true) {
    const labels: Record<string, string> = {
      get ISO_10360_PRECISION_GRADE_A(){return t("error.copy.metrologyStatusLabel.very.high.match.a")},
      get ISO_10360_STANDARD_GRADE_B(){return t("error.copy.metrologyStatusLabel.high.match.b")},
      get WORKSHOP_TOLERANCE_GRADE_C(){return t("error.copy.metrologyStatusLabel.workshop.accuracy.c")},
      get ROUGH_SCAN_GRADE_D(){return t("error.copy.metrologyStatusLabel.rough.scan.d")},
      get "Grade A"(){return t("error.copy.metrologyStatusLabel.very.high.match.a")},
      get "Grade B"(){return t("error.copy.metrologyStatusLabel.high.match.b")},
    };
    return (typeof grade === "string" ? labels[grade] : undefined)
      || (grade ? t("error.copy.metrologyStatusLabel.assessment.needs.review") : t("app.module.not.verified"));
  }
  const rmsDeviation = metrology["rms_deviation_mm"];
  return typeof rmsDeviation === "number" && Number.isFinite(rmsDeviation)
    ? t("error.copy.metrologyStatusLabel.approximate.estimate.no.verified.measurement.report")
    : t("app.module.not.verified");
}

function isCompilerCandidate(candidateValue: unknown): boolean {
  const lineage = record(record(candidateValue)["lineage"]);
  return lineage["schema_version"] === 1 && lineage["source_frame_id"] === "PARAMETRIC_INPUT"
    && (lineage["engine"] === "CAD_IR_COMPILER_V1" || lineage["engine"] === "CAD_SCRIPT_COMPILER_V1");
}

function candidateResultCopy(candidateValue: unknown): CandidateCopy {
  const candidate = record(candidateValue);
  const validation = record(candidate["validation"]);
  const solidCount = isInteger(validation["solid_count"]) ? validation["solid_count"]
    : isInteger(validation["solids_count"]) ? validation["solids_count"] : null;
  const openSurface = validation["status"] === "OPEN_SURFACE" || solidCount === 0;
  if (!openSurface && isCompilerCandidate(candidate)) return {
    state: "candidate",
    get title(){return t("app.setWizardResultCopy.model.ready.for.review")},
    get description(){return t("compiler.reviewDescription")},
  };
  if (!openSurface) return {
    state: "candidate",
    get title(){return t("app.setWizardResultCopy.model.ready.for.review")},
    get description(){return t("app.setWizardResultCopy.this.output.is.a.candidate.check.geometry.and")},
  };
  const lineage = record(candidate["lineage"]);
  const unknownRegions = [candidate["unknown_regions"], validation["unknown_regions"], lineage["unknown_regions"]]
    .filter(Array.isArray).flatMap(value => value as unknown[]);
  const qualityReview = record(validation["simplification_quality_review"] || candidate["simplification_quality_review"]);
  const qualityWarning = (): string => qualityReview["status"] === "REVIEW_REQUIRED"
    ? t("error.copy.candidateResultCopy.estimated.deviation.exceeded.the.simplification.limit.review.the") : "";
  const removedOrOccluded = unknownRegions.some(region => record(region)["reason"] === "REMOVED_OR_OCCLUDED_SURFACE_UNKNOWN");
  const count = (): string => solidCount === null ? "" : t("error.copy.candidateResultCopy.closed.solids", { p1: solidCount });
  return {
    state: "open_surface",
    get title(){return t("error.copy.candidateResultCopy.open.surface", { p1: count() })},
    get description(){return (removedOrOccluded
      ? t("error.copy.candidateResultCopy.this.is.an.open.surface.not.a.closed")
      : t("error.copy.candidateResultCopy.this.is.an.open.surface.not.a.closed.d584e8")) + qualityWarning()},
  };
}

function candidateSourceAssetId(candidateValue: unknown, projectAssetsValue: unknown = []): string {
  if (isCompilerCandidate(candidateValue)) return "";
  const candidate = record(candidateValue);
  const lineage = record(candidate["lineage"]);
  const sourceAssetId = lineage["source_asset_id"];
  if (typeof sourceAssetId === "string" && sourceAssetId) return sourceAssetId;
  const sourceAssets = lineage["source_assets"];
  const firstSource = Array.isArray(sourceAssets) ? record(sourceAssets[0]) : {};
  const assetId = firstSource["asset_id"];
  if (typeof assetId === "string" && assetId) return assetId;
  if (!Array.isArray(projectAssetsValue) || projectAssetsValue.length !== 1) return "";
  const onlyAssetId = record(projectAssetsValue[0])["asset_id"];
  return typeof onlyAssetId === "string" ? onlyAssetId : "";
}

function savedCandidateValidation(candidateValue: unknown): Data | null {
  const validation = record(record(candidateValue)["validation"]);
  if (validation["step_roundtrip_valid"] !== true && validation["brep_valid"] !== true) return null;
  if (validation["status"] === "VALID") return validation;
  const solidCount = isInteger(validation["solid_count"]) ? validation["solid_count"] : validation["solids_count"];
  return validation["status"] === "OPEN_SURFACE" && solidCount === 0 ? validation : null;
}

function mergeCandidateValidation(storedValidation: unknown, verifiedValidation: unknown): Data {
  return { ...record(storedValidation), ...record(verifiedValidation) };
}

function fixtureMeshReviewLabel(reviewValue: unknown): string {
  const review = record(reviewValue);
  if (review["status"] === "UNAVAILABLE") return t("error.copy.fixtureMeshReviewLabel.the.face.preview.could.not.be.prepared.safely");
  if (review["status"] !== "REVIEW_ONLY") return "";
  const afterPreview = record(review["after_preview"]);
  const cuts = (): string => review["after_preview"]
    ? t("error.copy.fixtureMeshReviewLabel.new.open.edges", { p1: afterPreview["new_boundary_edge_count"] as number }) : "";
  const deviation = record(afterPreview["deviation"]);
  const maxDeviation = deviation["max_mm"];
  const estimate = (): string => deviation["kind"] === "SAMPLED_ESTIMATE" && typeof maxDeviation === "number" && Number.isFinite(maxDeviation)
    ? t("error.copy.fixtureMeshReviewLabel.estimated.maximum.sampled.deviation.mm.this.is.not",
      { p1: maxDeviation.toLocaleString(getIntlLocale(), { maximumFractionDigits: 4 }) }) : "";
  return t("error.copy.fixtureMeshReviewLabel.face.review.possible.matches.uncertain.out.of", {
    p1: review["proposed_face_count"] as number, p2: review["uncertain_face_count"] as number, p3: review["face_count"] as number,
  }) + t("error.copy.fixtureMeshReviewLabel.protected.faces", {
    p1: review["protected_face_count"] as number || 0, p2: cuts(), p3: estimate(),
  }) + t("error.copy.fixtureMeshReviewLabel.this.is.an.approximate.review.faces.can.be");
}

function candidateCannotConfirmReason(candidateValue: unknown): string {
  if (!candidateValue) return "";
  const candidate = record(candidateValue);
  const lineage = record(candidate["lineage"]);
  const assessmentValue = own(candidate, "result_assessment") ? candidate["result_assessment"] : lineage["result_assessment"];
  const assessment = record(assessmentValue);
  if (assessment["user_confirmed"] === true) return t("error.copy.candidateCannotConfirmReason.this.candidate.has.already.been.confirmed");
  const validation = record(candidate["validation"]);
  const solidCount = isInteger(validation["solid_count"]) ? validation["solid_count"]
    : isInteger(validation["solids_count"]) ? validation["solids_count"] : null;
  const openSurface = validation["status"] === "OPEN_SURFACE" || solidCount === 0 || assessment["geometry_status"] === "OPEN_SURFACE";
  if (openSurface) return t("error.copy.candidateCannotConfirmReason.confirmation.unavailable.this.model.is.an.open.surface");
  if (assessment["geometry_status"] === "FAILED" || validation["status"] === "INVALID" || validation["brep_valid"] === false) {
    return t("error.copy.candidateCannotConfirmReason.confirmation.unavailable.geometry.did.not.validate.as.a");
  }
  if (isCompilerCandidate(candidate)) return t("compiler.noScanAssessment");
  if (assessment["transport_status"] !== "STEP_ROUNDTRIP_VALID" || validation["step_roundtrip_valid"] === false) {
    return t("error.copy.candidateCannotConfirmReason.confirmation.unavailable.geometry.could.not.be.verified.after");
  }
  if (assessment["validation_status"] === "INSUFFICIENT_DATA") {
    return t("error.copy.candidateCannotConfirmReason.confirmation.unavailable.there.is.not.enough.measurement.and");
  }
  return assessmentValue && assessment["geometry_status"] !== "VALID_BREP"
    ? t("error.copy.candidateCannotConfirmReason.confirmation.unavailable.this.model.has.not.been.verified") : "";
}

const api: ErrorCopyApi = {
  friendlyErrorMessage,
  cleaningConfirmationOutcome,
  cleaningScoreLabel,
  fixtureMeshReviewLabel,
  metrologyStatusLabel,
  candidateResultCopy,
  candidateSourceAssetId,
  isCompilerCandidate,
  savedCandidateValidation,
  mergeCandidateValidation,
  candidateCannotConfirmReason,
  scaleContextHelp: () => t("error.copy.scaleContextHelp.scale.converts.scan.units.into.real.millimeters.choose"),
  openSurfaceExplanation: () => t("error.copy.openSurfaceExplanation.an.open.surface.means.the.scan.does.not"),
};
root.Scan2CADErrorCopy = api;
})();
