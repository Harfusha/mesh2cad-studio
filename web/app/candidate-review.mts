import type { CandidateResultDocument } from './candidate-result.mjs';

type DataRecord = Record<string, unknown>;
type CandidateReviewDocument = CandidateResultDocument;

interface CandidateReviewOptions { preserveStage?: boolean }

export interface CandidateReviewDependencies {
  request(path: string, timeoutMs: number): Promise<unknown>;
  mergeValidation(stored: DataRecord, verified: DataRecord): DataRecord | null | undefined;
  element(id: string): HTMLElement | null;
  bindText(element: Element | null, render: () => string): unknown;
  translate(key: string, values?: Record<string, string | number>): string;
  locale(): string;
  metrologyStatusLabel(metrology: DataRecord): string | undefined;
  selectCandidate(id: string): void;
  renderCandidate(document: DataRecord): void;
  setResultCopy(document: DataRecord): void;
  renderDownloads(document: DataRecord): void;
  setWizardStep(step: number): void;
}

function record(value: unknown): DataRecord | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as DataRecord
    : null;
}

function candidate(value: unknown): CandidateReviewDocument {
  const parsed = record(value);
  if (!parsed || typeof parsed['candidate_id'] !== 'string' || parsed['candidate_id'].length === 0) {
    throw new TypeError('Candidate review response is missing its candidate ID.');
  }
  if (typeof parsed['revision'] !== 'number' || !Number.isSafeInteger(parsed['revision']) || parsed['revision'] < 0) {
    throw new TypeError('Candidate review response is missing its revision.');
  }
  return parsed as CandidateReviewDocument;
}

export function createCandidateReviewController(deps: CandidateReviewDependencies) {
  async function read(projectId: string, candidateId: string): Promise<CandidateReviewDocument> {
    const path = `/projects/${projectId}/cad/candidates/${candidateId}`;
    const document = candidate(await deps.request(path, 15_000));
    const storedValidation = record(document['validation']) ?? {};
    const verifiedValidation = record(await deps.request(`${path}/validate`, 30_000)) ?? {};
    document['validation'] = deps.mergeValidation(storedValidation, verifiedValidation)
      || { ...storedValidation, ...verifiedValidation };
    const validation = record(document['validation']) ?? {};
    document['result_assessment'] = record(validation['result_assessment']);
    return document;
  }

  function render(value: unknown, checkedValue: unknown, { preserveStage = false }: CandidateReviewOptions = {}): void {
    const document = candidate(value);
    const checked = record(checkedValue) ?? {};
    const previousValidation = record(document['validation']) ?? {};
    const validation = { ...previousValidation, ...checked };
    if (checked['status'] === 'OPEN_SURFACE') validation['volume_mm3'] = null;
    else if (typeof previousValidation['volume_mm3'] === 'number' && Number.isFinite(previousValidation['volume_mm3'])) {
      validation['volume_mm3'] = previousValidation['volume_mm3'];
    } else delete validation['volume_mm3'];
    document['validation'] = validation;

    const lineage = record(document['lineage']) ?? {};
    const metrology = record(lineage['metrology']) ?? {};
    const rms = typeof metrology['rms_deviation_mm'] === 'number' && Number.isFinite(metrology['rms_deviation_mm'])
      ? metrology['rms_deviation_mm']
      : Number.NaN;
    const grade = deps.element('m-stat-grade');
    const trusted = metrology['calibrated'] === true && metrology['certified'] === true;
    if (grade) {
      deps.bindText(grade, () => deps.metrologyStatusLabel(metrology) || deps.translate('app.module.not.verified'));
      grade.classList.toggle('is-trusted', trusted);
      grade.classList.toggle('is-estimated', !trusted && Number.isFinite(rms));
      grade.classList.toggle('is-unknown', !trusted && !Number.isFinite(rms));
    }
    const rmsElement = deps.element('m-stat-rms');
    if (rmsElement) deps.bindText(rmsElement, () => Number.isFinite(rms) ? `${rms.toFixed(3)} mm` : deps.translate('app.module.not.measured'));
    const volumeElement = deps.element('m-stat-volume');
    const volume = validation['volume_mm3'];
    if (volumeElement) deps.bindText(volumeElement, () => typeof volume === 'number' && Number.isFinite(volume)
      ? `${Math.round(volume).toLocaleString(deps.locale())} mm³` : '—');
    const primitives = lineage['primitives_detected_count'];
    const primitivesElement = deps.element('m-stat-prims');
    if (primitivesElement) deps.bindText(primitivesElement, () => typeof primitives === 'number' && Number.isFinite(primitives)
      ? deps.translate('app.module.features', { p1: primitives }) : deps.translate('app.module.unknown'));
    const deviationBadge = deps.element('hub-code-deviation-badge');
    if (deviationBadge) {
      deps.bindText(deviationBadge, () => '');
      deviationBadge.className = 'hub-code-deviation-badge';
      deviationBadge.hidden = true;
    }
    deps.selectCandidate(document['candidate_id']);
    deps.renderCandidate(document);
    deps.setResultCopy(document);
    deps.renderDownloads(document);
    if (!preserveStage) deps.setWizardStep(4);
  }

  return { read, render };
}

export interface WizardSavedModelOpenDependencies {
  projectId(): string | undefined;
  candidateId(): string;
  generation(): number;
  nextGeneration(): number;
  incrementCandidateGeneration(): void;
  readCandidate(projectId: string, candidateId: string): Promise<CandidateReviewDocument>;
  savedValidation(candidate: unknown): { status: unknown } | null;
  renderCandidate(candidate: unknown, validation: { status: unknown }, options: CandidateReviewOptions): void;
  loadPreviews(candidate: CandidateReviewDocument, projectId: string, candidateId: string, isCurrent: () => boolean): void;
  setButtonDisabled(disabled: boolean): void;
  setSavedStatus(render: () => string): void;
  missingSelectionError(): Error;
  translate(key: string): string;
  isTimeoutError(error: unknown): boolean;
}

export function createWizardSavedModelOpenAction(deps: WizardSavedModelOpenDependencies) {
  return async function openSavedModel(options: CandidateReviewOptions = {}): Promise<void> {
    const projectId = deps.projectId();
    const candidateId = deps.candidateId();
    const generation = deps.nextGeneration();
    deps.incrementCandidateGeneration();
    if (!projectId || !candidateId) throw deps.missingSelectionError();

    const isCurrent = (): boolean => generation === deps.generation()
      && projectId === deps.projectId()
      && candidateId === deps.candidateId();
    deps.setButtonDisabled(true);
    deps.setSavedStatus(() => deps.translate('app.module.loading.saved.model'));
    try {
      const candidate = await deps.readCandidate(projectId, candidateId);
      if (!isCurrent()) return;
      const validation = deps.savedValidation(candidate);
      if (!validation) {
        deps.setSavedStatus(() => deps.translate('app.module.the.model.could.not.be.loaded.or.verified'));
        return;
      }
      const status = validation['status'];
      if (status !== 'VALID' && status !== 'OPEN_SURFACE') {
        deps.setSavedStatus(() => deps.translate('app.module.the.model.could.not.be.verified.try.another'));
        return;
      }
      deps.renderCandidate(candidate, validation, options);
      deps.setSavedStatus(() => status === 'OPEN_SURFACE'
        ? deps.translate('app.module.open.surface.loaded.for.review.it.is.not')
        : deps.translate('app.module.candidate.loaded.for.review'));
      deps.loadPreviews(candidate, projectId, candidateId, isCurrent);
    } catch (error) {
      if (generation === deps.generation() && projectId === deps.projectId()) {
        deps.setSavedStatus(() => deps.translate(deps.isTimeoutError(error)
          ? 'app.module.the.server.did.not.respond.in.time.try'
          : 'app.module.the.model.could.not.be.loaded.or.verified'));
      }
      throw error;
    } finally {
      if (generation === deps.generation()) deps.setButtonDisabled(!deps.candidateId());
    }
  };
}
