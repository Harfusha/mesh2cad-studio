// Localized presentation uses the same service as the desktop shell.
(function(){
const { t, getLocale, getIntlLocale, onLocaleChange, bindText, appendText, bindAttribute, bindMarkup, translatedOption, setupLocalization } = typeof module === 'object' && module.exports
  ? require('./app/i18n-core.js') : globalThis.Scan2CADI18n;
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.Scan2CADErrorCopy = api;
})(typeof globalThis !== 'undefined' ? globalThis : null, function () {
  const CODE_MESSAGES = {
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
    get COPILOT_FAMILY_UNSUPPORTED(){return t('compiler.editDefinition')},
    get DOWNLOAD_CHECKSUM_MISSING(){return t("error.copy.module.download.stopped.verification.data.is.missing.refresh.the")},
    get DOWNLOAD_CHECKSUM_INVALID(){return t("error.copy.module.download.stopped.file.verification.data.is.invalid.refresh")},
    get DOWNLOAD_CHECKSUM_MISMATCH(){return t("error.copy.module.the.download.does.not.match.the.saved.output")},
    get DOWNLOAD_CHECK_UNAVAILABLE(){return t("error.copy.module.this.browser.cannot.verify.the.file.safely.refresh")},
  };

  const SIMPLIFICATION_GUARD_COPY = {
    BOUNDARY_GEOMETRY_CHANGED: 'error.simplification.boundary',
    MESH_TOPOLOGY_CHANGED: 'error.simplification.topology',
    COMPONENT_GAP_CLOSED: 'error.simplification.gap',
  };

  function errorCode(error) {
    const data = error && error.data;
    const candidates = [error?.code, data?.error?.code, data?.detail?.code, data?.code, data?.detail, data?.error];
    for (const value of candidates) {
      if (typeof value === 'string' && /^[A-Z][A-Z0-9_]{1,100}$/.test(value)) return value;
    }
    return '';
  }

  function friendlyErrorMessage(error) {
    if (error?.name === 'TimeoutError') return t('copy.network.timeout');
    const code = errorCode(error);
    const detail = error?.data?.detail;
    if (code === 'SIMPLIFICATION_DEVIATION_TOO_HIGH' &&
        Object.hasOwn(SIMPLIFICATION_GUARD_COPY, detail?.validation_reason)) {
      return t(SIMPLIFICATION_GUARD_COPY[detail.validation_reason]);
    }
    if (CODE_MESSAGES[code]) return CODE_MESSAGES[code];

    if (typeof detail === 'string' && /Smart reconstruction requires PyTorch/i.test(detail)) {
      return t("error.copy.friendlyErrorMessage.model.creation.is.unavailable.the.scan.remains.safely");
    }

    const status = Number(error?.status || 0);
    if (status === 401) return CODE_MESSAGES.UNAUTHORIZED;
    if (status === 409) return t("error.copy.friendlyErrorMessage.the.project.changed.refresh.its.data.and.try");
    if (status === 413) return CODE_MESSAGES.FILE_SIZE_LIMIT;
    if (status === 422) return t("error.copy.friendlyErrorMessage.the.file.could.not.be.read.check.that");
    if (status >= 500) return t("error.copy.friendlyErrorMessage.processing.failed.please.try.again");

    const message = String(error?.message || error || '').trim();
    if (/failed to fetch|networkerror|load failed/i.test(message)) {
      return t("error.copy.friendlyErrorMessage.connection.to.the.local.server.was.interrupted.check");
    }
    if (message && !/^(?:HTTP\s+\d|\{.*\}|[A-Z][A-Z0-9_]{2,})/.test(message)) return message;
    return t("app.run.this.step.could.not.be.completed.please.try");
  }

  function cleaningConfirmationOutcome(result) {
    const verified = result?.validation?.status === 'VALID' ||
      (result?.validation?.status === 'OPEN_SURFACE' &&
       (result.validation.brep_valid === true || result.validation.step_roundtrip_valid === true));
    const valid = result?.status === 'REVIEW_REQUIRED' && !!result.candidate_id && verified && !!result.artifacts?.['model.step']?.id;
    if (valid && result.validation.status === 'OPEN_SURFACE') return {valid: true,
      get message(){return t("error.copy.cleaningConfirmationOutcome.the.candidate.is.an.open.surface.not.a")}};
    if (valid) return {valid: true, get message(){return t("error.copy.cleaningConfirmationOutcome.the.new.candidate.passed.geometry.checks.occluded.areas")}};
    if (result?.reason === 'SURFACE_TOPOLOGY_REQUIRED') return {valid: false,
      get message(){return t("error.copy.cleaningConfirmationOutcome.the.model.cannot.be.created.safely.yet.add")}};
    return {valid: false, get message(){return Object.hasOwn(CODE_MESSAGES, result?.reason)
      ? CODE_MESSAGES[result.reason] : t("error.copy.cleaningConfirmationOutcome.the.model.could.not.be.verified.safely.review")}};
  }

  function cleaningScoreLabel(score) {
    return typeof score === 'number' && Number.isFinite(score) && score >= 0 && score <= 1
      ? t("error.copy.cleaningScoreLabel.approximate.match.score",{p1:Math.round(score * 100)})
      : t("error.copy.cleaningScoreLabel.approximate.match.score.unknown");
  }

  function metrologyStatusLabel(metrology) {
    const grade = metrology?.metrological_grade;
    if (metrology?.calibrated === true && metrology?.certified === true) {
      const labels = {
        get ISO_10360_PRECISION_GRADE_A(){return t("error.copy.metrologyStatusLabel.very.high.match.a")},
        get ISO_10360_STANDARD_GRADE_B(){return t("error.copy.metrologyStatusLabel.high.match.b")},
        get WORKSHOP_TOLERANCE_GRADE_C(){return t("error.copy.metrologyStatusLabel.workshop.accuracy.c")},
        get ROUGH_SCAN_GRADE_D(){return t("error.copy.metrologyStatusLabel.rough.scan.d")},
        get 'Grade A'(){return t("error.copy.metrologyStatusLabel.very.high.match.a")},
        get 'Grade B'(){return t("error.copy.metrologyStatusLabel.high.match.b")},
      };
      return labels[grade] || (grade ? t("error.copy.metrologyStatusLabel.assessment.needs.review") : t("app.module.not.verified"));
    }
    return typeof metrology?.rms_deviation_mm === 'number' && Number.isFinite(metrology.rms_deviation_mm)
      ? t("error.copy.metrologyStatusLabel.approximate.estimate.no.verified.measurement.report")
      : t("app.module.not.verified");
  }

  function candidateResultCopy(candidate) {
    const validation = candidate?.validation || {};
    const solidCount = Number.isInteger(validation.solid_count) ? validation.solid_count
      : Number.isInteger(validation.solids_count) ? validation.solids_count : null;
    const openSurface = validation.status === 'OPEN_SURFACE' || solidCount === 0;
    if (!openSurface && isCompilerCandidate(candidate)) return {
      state: 'candidate',
      get title(){return t('app.setWizardResultCopy.model.ready.for.review')},
      get description(){return t('compiler.reviewDescription')},
    };
    if (!openSurface) return {
      state: 'candidate',
      get title(){return t("app.setWizardResultCopy.model.ready.for.review")},
      get description(){return t("app.setWizardResultCopy.this.output.is.a.candidate.check.geometry.and")},
    };
    const unknown = [
      ...(Array.isArray(candidate?.unknown_regions) ? candidate.unknown_regions : []),
      ...(Array.isArray(validation.unknown_regions) ? validation.unknown_regions : []),
      ...(Array.isArray(candidate?.lineage?.unknown_regions) ? candidate.lineage.unknown_regions : []),
    ];
    const qualityReview = validation.simplification_quality_review || candidate?.simplification_quality_review;
    const qualityWarning = ()=>(qualityReview?.status === 'REVIEW_REQUIRED'
      ? t("error.copy.candidateResultCopy.estimated.deviation.exceeded.the.simplification.limit.review.the") : '');
    const removedOrOccluded = unknown.some(region => region?.reason === 'REMOVED_OR_OCCLUDED_SURFACE_UNKNOWN');
    const count = ()=>(solidCount === null ? '' : t("error.copy.candidateResultCopy.closed.solids",{p1:solidCount}));
    return {
      state: 'open_surface',
      get title(){return t("error.copy.candidateResultCopy.open.surface",{p1:count()})},
      get description(){return removedOrOccluded
        ? t("error.copy.candidateResultCopy.this.is.an.open.surface.not.a.closed") + qualityWarning()
        : t("error.copy.candidateResultCopy.this.is.an.open.surface.not.a.closed.d584e8") + qualityWarning()},
    };
  }

  function isCompilerCandidate(candidate) {
    const lineage = candidate?.lineage;
    return lineage?.schema_version === 1 && lineage.source_frame_id === 'PARAMETRIC_INPUT'
      && ['CAD_IR_COMPILER_V1', 'CAD_SCRIPT_COMPILER_V1'].includes(lineage.engine);
  }

  function candidateSourceAssetId(candidate, projectAssets = []) {
    if (isCompilerCandidate(candidate)) return '';
    const lineage = candidate?.lineage || {};
    if (typeof lineage.source_asset_id === 'string' && lineage.source_asset_id) return lineage.source_asset_id;
    const source = Array.isArray(lineage.source_assets) ? lineage.source_assets[0] : null;
    if (typeof source?.asset_id === 'string' && source.asset_id) return source.asset_id;
    return Array.isArray(projectAssets) && projectAssets.length === 1 && typeof projectAssets[0]?.asset_id === 'string'
      ? projectAssets[0].asset_id : '';
  }

  function savedCandidateValidation(candidate) {
    const validation = candidate?.validation;
    if (validation?.step_roundtrip_valid !== true && validation?.brep_valid !== true) return null;
    if (validation.status === 'VALID') return validation;
    const solidCount = Number.isInteger(validation.solid_count) ? validation.solid_count : validation.solids_count;
    return validation.status === 'OPEN_SURFACE' && solidCount === 0 ? validation : null;
  }

  function mergeCandidateValidation(storedValidation, verifiedValidation) {
    const stored = storedValidation && typeof storedValidation === 'object' && !Array.isArray(storedValidation)
      ? storedValidation : {};
    const verified = verifiedValidation && typeof verifiedValidation === 'object' && !Array.isArray(verifiedValidation)
      ? verifiedValidation : {};
    return { ...stored, ...verified };
  }

  function fixtureMeshReviewLabel(review) {
    if (review?.status === 'UNAVAILABLE') return t("error.copy.fixtureMeshReviewLabel.the.face.preview.could.not.be.prepared.safely");
    if (review?.status !== 'REVIEW_ONLY') return '';
    const cuts = ()=>(review.after_preview ? t("error.copy.fixtureMeshReviewLabel.new.open.edges",{p1:review.after_preview.new_boundary_edge_count}) : '');
    const deviation = review.after_preview?.deviation;
    const estimate = ()=>(deviation?.kind === 'SAMPLED_ESTIMATE' && Number.isFinite(deviation.max_mm)
      ? t("error.copy.fixtureMeshReviewLabel.estimated.maximum.sampled.deviation.mm.this.is.not",{p1:deviation.max_mm.toLocaleString(getIntlLocale(),{maximumFractionDigits:4})}) : '');
    return t("error.copy.fixtureMeshReviewLabel.face.review.possible.matches.uncertain.out.of",{p1:review.proposed_face_count,p2:review.uncertain_face_count,p3:review.face_count}) +
      t("error.copy.fixtureMeshReviewLabel.protected.faces",{p1:review.protected_face_count || 0,p2:cuts(),p3:estimate()}) +
      t("error.copy.fixtureMeshReviewLabel.this.is.an.approximate.review.faces.can.be");
  }

  function candidateCannotConfirmReason(candidate) {
    if (!candidate) return '';
    const assessment = Object.prototype.hasOwnProperty.call(candidate, 'result_assessment')
      ? candidate.result_assessment : candidate.lineage?.result_assessment;
    if (assessment?.user_confirmed === true) {
      return t("error.copy.candidateCannotConfirmReason.this.candidate.has.already.been.confirmed");
    }
    const validation = candidate?.validation || {};
    const solidCount = Number.isInteger(validation.solid_count) ? validation.solid_count
      : Number.isInteger(validation.solids_count) ? validation.solids_count : null;
    const openSurface = validation.status === 'OPEN_SURFACE' || solidCount === 0 || assessment?.geometry_status === 'OPEN_SURFACE';
    if (openSurface) {
      return t("error.copy.candidateCannotConfirmReason.confirmation.unavailable.this.model.is.an.open.surface");
    }
    if (assessment?.geometry_status === 'FAILED' || validation.status === 'INVALID' || validation.brep_valid === false) {
      return t("error.copy.candidateCannotConfirmReason.confirmation.unavailable.geometry.did.not.validate.as.a");
    }
    if (isCompilerCandidate(candidate)) return t('compiler.noScanAssessment');
    if (assessment?.transport_status !== 'STEP_ROUNDTRIP_VALID' || validation.step_roundtrip_valid === false) {
      return t("error.copy.candidateCannotConfirmReason.confirmation.unavailable.geometry.could.not.be.verified.after");
    }
    if (assessment?.validation_status === 'INSUFFICIENT_DATA') {
      return t("error.copy.candidateCannotConfirmReason.confirmation.unavailable.there.is.not.enough.measurement.and");
    }
    if (assessment && assessment.geometry_status !== 'VALID_BREP') {
      return t("error.copy.candidateCannotConfirmReason.confirmation.unavailable.this.model.has.not.been.verified");
    }
    return '';
  }

  function scaleContextHelp() {
    return t("error.copy.scaleContextHelp.scale.converts.scan.units.into.real.millimeters.choose");
  }

  function openSurfaceExplanation() {
    return t("error.copy.openSurfaceExplanation.an.open.surface.means.the.scan.does.not");
  }

  return { friendlyErrorMessage, cleaningConfirmationOutcome, cleaningScoreLabel, fixtureMeshReviewLabel, metrologyStatusLabel, candidateResultCopy, candidateSourceAssetId, isCompilerCandidate, savedCandidateValidation, mergeCandidateValidation, candidateCannotConfirmReason, scaleContextHelp, openSurfaceExplanation };
});

})();
