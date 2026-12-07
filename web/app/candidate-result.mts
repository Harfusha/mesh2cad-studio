interface CandidateValidation extends Record<string, unknown> {
  volume_mm3?: number | null;
  simplification_deviation?: (Record<string, unknown> & { max_mm?: number | null }) | null;
  planar_patch_aggregation?: (Record<string, unknown> & { max_projection_mm?: number | null }) | null;
  simplification_quality_review?: (Record<string, unknown> & { status?: string | null }) | null;
  geometry_evidence?: unknown;
}

export interface CandidateResultAssessment extends Record<string, unknown> {
  geometry_status?: string;
  validation_status?: string;
  transport_status?: string;
  user_confirmed?: boolean;
}

export interface CandidateResultDocument extends Record<string, unknown> {
  candidate_id: string;
  revision: number;
  primitives?: unknown[] | null;
  primitives_detected_count?: number | null;
  validation?: CandidateValidation | null;
  metrology?: Record<string, unknown> | null;
  artifacts?: Record<string, unknown> | null;
  cad_ir?: Record<string, unknown> | null;
  lineage?: Record<string, unknown> | null;
  result_assessment?: CandidateResultAssessment | null;
}

export interface CandidateBuildReference {
  candidate_id: string;
  revision: number;
}

type CandidateRenderDocument = Omit<CandidateResultDocument, 'revision'> & { revision?: number };

export interface CandidateResultState {
  candidate: CandidateResultDocument | null;
}

export interface CandidateResultDependencies {
  state: CandidateResultState;
  currentProject: () => { id: string } | null;
  projectGeneration: () => number;
  candidateGeneration: () => number;
  updateRevision: (revision: number) => void;
  clearCadPreview: () => void;
  renderCandidate: (candidate: CandidateResultDocument) => void;
  renderWizardDownloads: (candidate: CandidateResultDocument) => void;
  refreshCandidates: () => Promise<unknown>;
  element: (id: string) => HTMLElement | null;
  designIntentEnabled: () => boolean;
  loadModelPreview: (projectId: string, candidateId: string, isCurrent: () => boolean) => Promise<unknown>;
  showDownloads: (artifacts: Record<string, unknown>) => void;
  candidateUnknownRegions: (candidate: CandidateResultDocument) => unknown[];
  candidateObservedOpenBoundaries: (candidate: CandidateResultDocument) => unknown[];
  setUnknownRegions: (regions: unknown[]) => void;
  setObservedOpenBoundaries: (boundaries: unknown[]) => void;
  setGeometryEvidence: (evidence: unknown) => void;
  bindText: (element: Element | null, render: () => string) => void;
  translate: (key: string, values?: Record<string, string | number | null | undefined>) => string;
  intlLocale: () => string;
  metrologyStatusLabel: (metrology: Record<string, unknown>) => string | undefined;
  isOpenSurfaceCandidate: (candidate: CandidateResultDocument) => boolean;
  setWizardResultCopy: (candidate: CandidateResultDocument) => void;
  setWizardStep: (step: number) => void;
  selectCandidate: (candidateId: string) => void;
  report: (message: () => string) => void;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function readCandidateBuildReference(value: unknown): CandidateBuildReference {
  if (!isRecord(value) || typeof value['candidate_id'] !== 'string' || value['candidate_id'].length === 0
    || typeof value['revision'] !== 'number' || !Number.isSafeInteger(value['revision']) || value['revision'] < 0) {
    throw new TypeError('Invalid candidate build reference');
  }
  return { candidate_id: value['candidate_id'], revision: value['revision'] };
}

function optionalRecord(value: unknown, label: string): Record<string, unknown> | null | undefined {
  if (value === undefined || value === null) return value;
  if (!isRecord(value)) throw new TypeError(`Invalid candidate result ${label}`);
  return value;
}

function optionalFiniteNumber(value: unknown, label: string): number | null | undefined {
  if (value === undefined || value === null) return value;
  if (typeof value !== 'number' || !Number.isFinite(value)) throw new TypeError(`Invalid candidate result ${label}`);
  return value;
}

function readCandidateResult(value: unknown): CandidateResultDocument {
  if (!isRecord(value) || typeof value['candidate_id'] !== 'string' || value['candidate_id'].length === 0 ||
    typeof value['revision'] !== 'number' || !Number.isSafeInteger(value['revision']) || value['revision'] < 0) {
    throw new TypeError('Invalid reconstruction candidate result');
  }
  const validation = optionalRecord(value['validation'], 'validation');
  let parsedValidation: CandidateValidation | null | undefined;
  if (validation) {
    const volume = optionalFiniteNumber(validation['volume_mm3'], 'volume');
    const deviation = optionalRecord(validation['simplification_deviation'], 'simplification deviation');
    let simplificationDeviation: CandidateValidation['simplification_deviation'];
    if (deviation) {
      const max = optionalFiniteNumber(deviation['max_mm'], 'simplification deviation maximum');
      simplificationDeviation = { ...deviation, ...(max !== undefined ? { max_mm: max } : {}) };
    } else {
      simplificationDeviation = deviation;
    }
    parsedValidation = {
      ...validation,
      ...(volume !== undefined ? { volume_mm3: volume } : {}),
      ...(simplificationDeviation !== undefined ? { simplification_deviation: simplificationDeviation } : {}),
    };
  } else {
    parsedValidation = validation;
  }
  const metrology = optionalRecord(value['metrology'], 'metrology');
  const artifacts = optionalRecord(value['artifacts'], 'artifacts');
  const cadIr = optionalRecord(value['cad_ir'], 'CAD IR');
  const lineage = optionalRecord(value['lineage'], 'lineage');
  const resultAssessment = optionalRecord(value['result_assessment'], 'result assessment');
  const primitives = value['primitives'];
  if (primitives !== undefined && primitives !== null && !Array.isArray(primitives)) {
    throw new TypeError('Invalid reconstruction candidate primitives');
  }
  const primitiveCount = value['primitives_detected_count'];
  if (primitiveCount !== undefined && primitiveCount !== null &&
    (typeof primitiveCount !== 'number' || !Number.isSafeInteger(primitiveCount) || primitiveCount < 0)) {
    throw new TypeError('Invalid reconstruction candidate primitive count');
  }
  return {
    ...value,
    candidate_id: value['candidate_id'],
    revision: value['revision'],
    ...(primitives !== undefined ? { primitives } : {}),
    ...(primitiveCount !== undefined ? { primitives_detected_count: primitiveCount } : {}),
    ...(parsedValidation !== undefined ? { validation: parsedValidation } : {}),
    ...(metrology !== undefined ? { metrology } : {}),
    ...(artifacts !== undefined ? { artifacts } : {}),
    ...(cadIr !== undefined ? { cad_ir: cadIr } : {}),
    ...(lineage !== undefined ? { lineage } : {}),
    ...(resultAssessment !== undefined ? { result_assessment: resultAssessment } : {}),
  };
}

export function createCandidateResultController(deps: CandidateResultDependencies) {
  return async function show(value: unknown, reportMessage: () => string): Promise<void> {
    const candidate = readCandidateResult(value);
    const project = deps.currentProject();
    if (!project) return;
    const projectId = project.id;
    const projectGeneration = deps.projectGeneration();
    const candidateGeneration = deps.candidateGeneration();
    const isCurrent = (): boolean => deps.currentProject()?.id === projectId &&
      deps.projectGeneration() === projectGeneration && deps.candidateGeneration() === candidateGeneration;
    if (!isCurrent()) return;

    deps.updateRevision(candidate.revision);
    deps.state.candidate = candidate;
    deps.clearCadPreview();
    deps.renderCandidate(candidate);
    deps.renderWizardDownloads(candidate);
    await deps.refreshCandidates();
    if (!isCurrent()) return;

    const ransac = deps.element('chk-ransac');
    if (ransac) ransac.className = candidate.primitives || candidate.primitives_detected_count != null ? 'done' : '';
    const sdf = deps.element('chk-sdf');
    if (sdf) sdf.className = 'done';
    const vision = deps.element('chk-vision');
    if (vision) vision.className = deps.designIntentEnabled() ? 'done' : '';
    const brep = deps.element('chk-brep');
    if (brep) brep.className = candidate.validation ? 'done' : '';
    const metrologyStep = deps.element('chk-metrology');
    if (metrologyStep) metrologyStep.className = candidate.metrology ? 'done' : '';

    await deps.loadModelPreview(projectId, candidate.candidate_id, isCurrent);
    if (!isCurrent()) return;
    if (candidate.artifacts) deps.showDownloads(candidate.artifacts);
    deps.setUnknownRegions(deps.candidateUnknownRegions(candidate));
    deps.setObservedOpenBoundaries(deps.candidateObservedOpenBoundaries(candidate));
    deps.setGeometryEvidence(candidate.validation?.['geometry_evidence'] || null);

    const metrology = candidate.metrology || {};
    const rms = Number(metrology['rms_deviation_mm']);
    const primitiveCount = candidate.primitives_detected_count ?? candidate.primitives?.length;
    const grade = deps.element('m-stat-grade');
    if (grade) {
      const trusted = metrology['calibrated'] === true && metrology['certified'] === true;
      deps.bindText(grade, () => deps.metrologyStatusLabel(metrology) || deps.translate('app.module.not.verified'));
      grade.classList.toggle('is-trusted', trusted);
      grade.classList.toggle('is-estimated', !trusted && Number.isFinite(rms));
      grade.classList.toggle('is-unknown', !trusted && !Number.isFinite(rms));
    }
    const rmsElement = deps.element('m-stat-rms');
    if (rmsElement) deps.bindText(rmsElement, () => Number.isFinite(rms)
      ? `${rms.toFixed(3)} mm` : deps.translate('app.module.not.measured'));
    const volumeElement = deps.element('m-stat-volume');
    if (volumeElement) deps.bindText(volumeElement, () => candidate.validation?.volume_mm3 != null
      ? `${Math.round(candidate.validation.volume_mm3).toLocaleString()} mm³` : '—');
    const primitiveElement = deps.element('m-stat-prims');
    if (primitiveElement) deps.bindText(primitiveElement, () => primitiveCount == null
      ? deps.translate('app.module.unknown') : deps.translate('app.module.features', { p1: primitiveCount }));

    if (deps.isOpenSurfaceCandidate(candidate)) {
      const dxf = deps.element('cad-dxf-export') as HTMLButtonElement | null;
      if (dxf) dxf.disabled = true;
      const certificate = deps.element('metrology-cert-view') as HTMLButtonElement | null;
      if (certificate) certificate.disabled = true;
    }
    deps.setWizardResultCopy(candidate);
    deps.renderWizardDownloads(candidate);
    await deps.refreshCandidates();
    if (!isCurrent()) return;
    deps.selectCandidate(candidate.candidate_id);
    deps.setWizardStep(4);
    deps.report(reportMessage);
  };
}

export interface CandidateRenderDependencies {
  document: Pick<Document, 'createElement'>;
  element(id: string): HTMLElement | null;
  input(id: string): HTMLInputElement | null;
  button(id: string): HTMLButtonElement | null;
  bindText(element: Element | null, render: () => string): unknown;
  translate(key: string, values?: Record<string, string | number>): string;
  intlLocale(): string;
  isCompilerCandidate(candidate: unknown): boolean;
  isOpenSurfaceCandidate(candidate: CandidateRenderDocument): boolean;
  candidateCannotConfirmReason(candidate: CandidateRenderDocument): string;
  hasEditableParameters(candidate: CandidateRenderDocument): boolean;
  parameterKeys(family: string): readonly string[];
  labels: Readonly<Record<string, string>>;
  updateModelIdentity(candidate: CandidateRenderDocument): void;
  viewer(): {
    cancelCadFeatureSelection?(): void;
    setUnknownRegions?(regions: unknown[]): void;
    setObservedOpenBoundaries?(boundaries: unknown[]): void;
    setGeometryEvidence?(evidence: unknown): void;
    setGhostWireframe?(spec: { type: 'sleeve' | 'cylinder'; params: Record<string, number> }): void;
  } | null;
  candidateUnknownRegions(candidate: CandidateRenderDocument): unknown[];
  candidateObservedOpenBoundaries(candidate: CandidateRenderDocument): unknown[];
  updateProExportHub(candidate: CandidateRenderDocument): void;
  controls(): void;
}

type DataRecord = Record<string, unknown>;

function record(value: unknown): DataRecord | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as DataRecord
    : null;
}

function finiteNumber(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined;
}

export function renderCandidateView(deps: CandidateRenderDependencies, value: unknown): void {
  if (!isRecord(value) || typeof value['candidate_id'] !== 'string' || value['candidate_id'].length === 0) {
    throw new TypeError('Invalid reconstruction candidate view');
  }
  const candidate = value as CandidateRenderDocument;
  const compiled = deps.isCompilerCandidate(candidate);
  deps.updateModelIdentity(candidate);
  const reviewResult = deps.button('hub-review-script-result');
  if (reviewResult) { reviewResult.hidden = true; reviewResult.onclick = null; }
  const cadIr = record(candidate['cad_ir']);
  const family = cadIr?.['family'];
  const familyName = typeof family === 'string' ? family : '';
  const autotune = deps.element('cad-autotune');
  if (autotune) autotune.hidden = compiled || familyName !== 'PLATE_FOUR_HOLES';
  const viewer = deps.viewer();
  viewer?.cancelCadFeatureSelection?.();
  const selection = deps.button('cad-feature-select');
  if (selection) selection.disabled = true;
  deps.bindText(deps.element('cad-feature-select-status'), () =>
    deps.translate('app.renderCandidate.load.the.cad.surface.preview.to.select.a'));
  const featureTree = deps.element('cad-feature-tree');
  featureTree?.replaceChildren();
  if (featureTree) featureTree.hidden = true;
  viewer?.setUnknownRegions?.(deps.candidateUnknownRegions(candidate));
  viewer?.setObservedOpenBoundaries?.(deps.candidateObservedOpenBoundaries(candidate));

  const validation = record(candidate['validation']);
  const lineage = record(candidate['lineage']);
  viewer?.setGeometryEvidence?.(validation?.['geometry_evidence'] || lineage?.['geometry_evidence'] || null);
  const rawAssessment = Object.prototype.hasOwnProperty.call(candidate, 'result_assessment')
    ? candidate['result_assessment'] : lineage?.['result_assessment'];
  const assessment = record(rawAssessment);
  const geometryLabels: Readonly<Record<string, string>> = {
    VALID_BREP: 'app.renderCandidate.closed.brep.solid',
    OPEN_SURFACE: 'app.renderCandidate.open.surface',
    INSUFFICIENT_DATA: 'copy.not.enough.data',
    AMBIGUOUS: 'app.renderCandidate.ambiguous.result',
    FAILED: 'app.renderCandidate.invalid.geometry',
    REVIEW_REQUIRED: 'app.renderCandidate.awaiting.review',
  };
  const validationLabels: Readonly<Record<string, string>> = {
    VALID: 'app.renderCandidate.valid',
    INVALID: 'app.renderCandidate.invalid',
    INSUFFICIENT_DATA: 'copy.not.enough.data',
    REVIEW_REQUIRED: 'app.renderCandidate.awaiting.review',
  };
  const geometryLabel = (): string => deps.translate(
    geometryLabels[String(assessment?.['geometry_status'])] ?? 'app.module.not.verified');
  const validationLabel = (): string => deps.translate(
    validationLabels[String(assessment?.['validation_status'])] ?? 'app.module.not.verified');
  const confirmable = assessment?.['geometry_status'] === 'VALID_BREP'
    && assessment['validation_status'] === 'VALID'
    && assessment['transport_status'] === 'STEP_ROUNDTRIP_VALID';
  const approvalLabel = (): string => deps.translate(assessment?.['user_confirmed'] === true
    ? 'app.renderCandidate.confirmed.by.you'
    : confirmable ? 'app.renderCandidate.waiting.for.your.confirmation'
      : 'app.renderCandidate.cannot.be.approved.as.a.brep.solid');
  const assessmentCopy = (): string => assessment
    ? deps.translate('app.renderCandidate.geometry.validation.step.transfer.candidate', {
      p1: geometryLabel(), p2: validationLabel(),
      p3: assessment['transport_status'] === 'STEP_ROUNDTRIP_VALID'
        ? deps.translate('app.renderCandidate.verified') : deps.translate('app.renderCandidate.not.verified'),
      p4: approvalLabel(),
    })
    : '';
  const confirm = deps.element('candidate-confirm');
  if (confirm) confirm.hidden = !(confirmable && assessment?.['user_confirmed'] !== true
    && Object.prototype.hasOwnProperty.call(candidate, 'result_assessment'));

  const open = deps.isOpenSurfaceCandidate(candidate);
  const cannotConfirmReason = (): string => deps.candidateCannotConfirmReason(candidate);
  const cannotConfirm = deps.element('candidate-cannot-confirm-reason');
  if (cannotConfirm) {
    const reasonContainer = deps.element(open ? 'wizard-open-surface-help' : 'candidate-approval');
    if (reasonContainer && cannotConfirm.parentElement !== reasonContainer) reasonContainer.append(cannotConfirm);
    if (!confirmable && cannotConfirmReason()) {
      deps.bindText(cannotConfirm, cannotConfirmReason);
      cannotConfirm.hidden = false;
      cannotConfirm.className = 'candidate-cannot-confirm';
    } else {
      cannotConfirm.hidden = true;
      deps.bindText(cannotConfirm, () => '');
    }
  }

  const simplification = record(validation?.['simplification_deviation']);
  const planarFit = record(validation?.['planar_patch_aggregation']);
  const qualityReview = record(validation?.['simplification_quality_review'])?.['status'] === 'REVIEW_REQUIRED';
  const deviation = finiteNumber(simplification?.['max_mm']);
  const planarFitDeviation = finiteNumber(planarFit?.['max_projection_mm']);
  const editable = deps.hasEditableParameters(candidate);
  deps.bindText(deps.element('lineage'), () => assessmentCopy()
    + deps.translate('app.renderCandidate.the.model.is.saved.as.a.candidate.for')
    + (compiled ? deps.translate('compiler.originHelp') : lineage?.['parent_candidate_id']
      ? deps.translate('app.renderCandidate.created.by.editing.an.earlier.model')
      : deps.translate('app.renderCandidate.the.original.scan.is.preserved'))
    + (deviation !== undefined ? deps.translate(
      'app.renderCandidate.estimated.maximum.simplification.deviation.from.samples.mm.this', {
        p1: deviation.toLocaleString(deps.intlLocale(), { maximumSignificantDigits: 4 }),
      }) : '')
    + (planarFitDeviation !== undefined && planarFitDeviation > 0 ? deps.translate(
      'app.renderCandidate.estimated.surface.fitting.deviation.mm.this.is.not', {
        p1: planarFitDeviation.toLocaleString(deps.intlLocale(), { maximumSignificantDigits: 4 }),
      }) : '')
    + (qualityReview ? deps.translate('app.renderCandidate.estimated.deviation.exceeded.the.simplification.limit.check.the') : '')
    + (!compiled && !editable ? deps.translate(
      'app.renderCandidate.this.mesh.cannot.be.edited.through.dimensions.continue') : ''));

  const rebuildParams = deps.element('rebuild-params');
  rebuildParams?.replaceChildren();
  const parameters = record(cadIr?.['parameters']);
  const editableKeys = editable && familyName ? deps.parameterKeys(familyName) : [];
  const updateGhost = (): void => {
    const liveParams: Record<string, number> = {};
    for (const key of editableKeys) {
      const input = deps.input(`edit-${key}`);
      if (input) liveParams[key] = Number(input.value);
    }
    viewer?.setGhostWireframe?.({
      type: familyName === 'COAXIAL_THROUGH_BORE_SLEEVE' ? 'sleeve' : 'cylinder',
      params: liveParams,
    });
  };
  if (rebuildParams) {
    for (const key of editableKeys) {
      const parameter = record(parameters?.[key]);
      if (!parameter) continue;
      const value = parameter['value'];
      const label = deps.document.createElement('label');
      deps.bindText(label, () => `${deps.labels[key] || key}${deps.translate('app.renderCandidate.locked')}`);
      const input = deps.document.createElement('input');
      input.id = `edit-${key}`;
      input.type = 'number';
      input.step = 'any';
      input.min = '0.000001';
      input.value = String(value);
      const currentValue = Number(value) || 10;
      const slider = deps.document.createElement('input');
      slider.id = `slider-${key}`;
      slider.type = 'range';
      slider.min = String(Math.max(0.1, currentValue * 0.2).toFixed(2));
      slider.max = String((currentValue * 2.5).toFixed(2));
      slider.step = String(Math.max(0.01, currentValue * 0.01).toFixed(3));
      slider.value = String(currentValue);
      slider.className = 'rebuild-range-slider';
      slider.addEventListener('input', () => { input.value = slider.value; updateGhost(); });
      input.addEventListener('input', () => { slider.value = input.value; updateGhost(); });
      label.append(input, slider);
      rebuildParams.append(label);
    }
  }
  const unlockEdited = deps.input('unlock-edited');
  const rebuildConfirm = deps.input('rebuild-confirm');
  if (unlockEdited) unlockEdited.checked = false;
  if (rebuildConfirm) rebuildConfirm.checked = false;
  deps.controls();
  deps.updateProExportHub(candidate);
}
