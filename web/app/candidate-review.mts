type DataRecord = Record<string, unknown>;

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

function candidate(value: unknown): DataRecord {
  const parsed = record(value);
  if (!parsed || typeof parsed['candidate_id'] !== 'string' || parsed['candidate_id'].length === 0) {
    throw new TypeError('Candidate review response is missing its candidate ID.');
  }
  return parsed;
}

export function createCandidateReviewController(deps: CandidateReviewDependencies) {
  async function read(projectId: string, candidateId: string): Promise<DataRecord> {
    const path = `/projects/${projectId}/cad/candidates/${candidateId}`;
    const document = candidate(await deps.request(path, 15_000));
    const storedValidation = record(document['validation']) ?? {};
    const verifiedValidation = record(await deps.request(`${path}/validate`, 30_000)) ?? {};
    document['validation'] = deps.mergeValidation(storedValidation, verifiedValidation)
      || { ...storedValidation, ...verifiedValidation };
    const validation = record(document['validation']) ?? {};
    document['result_assessment'] = validation['result_assessment'] ?? null;
    return document;
  }

  function render(value: unknown, checkedValue: unknown): void {
    const document = candidate(value);
    const checked = record(checkedValue) ?? {};
    const previousValidation = record(document['validation']) ?? {};
    const validation = {
      ...previousValidation,
      ...checked,
      volume_mm3: checked['status'] === 'OPEN_SURFACE' ? null : previousValidation['volume_mm3'],
    };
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
    deps.selectCandidate(document['candidate_id'] as string);
    deps.renderCandidate(document);
    deps.setResultCopy(document);
    deps.renderDownloads(document);
    deps.setWizardStep(4);
  }

  return { read, render };
}
