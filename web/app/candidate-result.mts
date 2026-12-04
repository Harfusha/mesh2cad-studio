interface CandidateValidation extends Record<string, unknown> {
  volume_mm3?: number | null;
  simplification_deviation?: (Record<string, unknown> & { max_mm?: number | null }) | null;
}

export interface CandidateResultDocument extends Record<string, unknown> {
  candidate_id: string;
  revision: number;
  primitives?: unknown[] | null;
  primitives_detected_count?: number | null;
  validation?: CandidateValidation | null;
  metrology?: Record<string, unknown> | null;
  artifacts?: Record<string, unknown> | null;
}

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
  loadModelPreview: (projectId: string, candidateId: string, isCurrent: () => boolean) => Promise<void>;
  showDownloads: (artifacts: Record<string, unknown>) => void;
  candidateUnknownRegions: (candidate: CandidateResultDocument) => unknown[];
  candidateObservedOpenBoundaries: (candidate: CandidateResultDocument) => unknown[];
  setUnknownRegions: (regions: unknown[]) => void;
  setObservedOpenBoundaries: (boundaries: unknown[]) => void;
  setGeometryEvidence: (evidence: unknown) => void;
  bindText: (element: Element | null | undefined, render: () => string) => void;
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
