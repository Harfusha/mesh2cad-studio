export interface CandidatePreviewEvidence {
  validation?: { geometry_evidence?: unknown } | null;
  lineage?: { geometry_evidence?: unknown } | null;
}

export interface CandidatePreviewDocument extends CandidatePreviewEvidence {
  candidate_id: string;
}

export interface CandidatePreviewViewer {
  setPreview(preview: unknown): void;
  setCadPreview(preview: unknown): void;
  clearCadPreview?(): void;
}

export interface CandidatePreviewDependencies {
  generation(): number;
  beginPreview(clearSource: boolean): number;
  sourceAssetId(candidate: CandidatePreviewDocument, assets: unknown): string | null | undefined;
  assets(): unknown;
  requestPreview(path: string): Promise<unknown>;
  waitForViewer(): Promise<CandidatePreviewViewer>;
  restoreEvidence(candidate: CandidatePreviewDocument): void;
  setFeedback(key?: string, retry?: () => Promise<void>): void;
  bindText(element: Element | null, render: () => string): void;
  element(id: string): Element | null;
  translate(key: string, values?: Record<string, string>): string;
}

export interface CandidateModelPreviewDependencies {
  projectId(): string | undefined;
  projectGeneration(): number;
  candidateGeneration(): number;
  previewGeneration(): number;
  beginPreview(): number;
  requestPreview(projectId: string, candidateId: string): Promise<unknown>;
  waitForViewer(): Promise<CandidatePreviewViewer>;
  currentCandidate(): CandidatePreviewDocument | null;
  restoreEvidence(candidate: CandidatePreviewDocument): void;
  clearCadPreview(): void;
  setFeedback(key?: string, retry?: () => Promise<void>): void;
}

export function createCandidatePreviewLoader(deps: CandidatePreviewDependencies) {
  return async function loadCandidatePreviews(
    candidate: CandidatePreviewDocument,
    projectId: string,
    candidateId: string,
    isSelected: () => boolean,
  ): Promise<void> {
    const generation = deps.beginPreview(true);
    const isCurrent = (): boolean => deps.generation() === generation && isSelected();
    const sourceAssetId = deps.sourceAssetId(candidate, deps.assets());
    const results = await Promise.allSettled([
      sourceAssetId
        ? deps.requestPreview(`/projects/${projectId}/assets/${encodeURIComponent(sourceAssetId)}/preview?max_points=3000`)
        : Promise.resolve(null),
      deps.requestPreview(`/projects/${projectId}/cad/candidates/${encodeURIComponent(candidateId)}/preview`),
    ]);
    if (!isCurrent()) return;

    let viewer: CandidatePreviewViewer;
    try {
      viewer = await deps.waitForViewer();
    } catch {
      if (isCurrent()) deps.setFeedback('viewer.previewFailed', async () => {
        if (isCurrent()) await loadCandidatePreviews(candidate, projectId, candidateId, isSelected);
      });
      return;
    }
    if (!isCurrent()) return;

    let scanMissing = Boolean(sourceAssetId) && results[0]?.status !== 'fulfilled';
    let cadMissing = results[1]?.status !== 'fulfilled';
    try {
      if (results[0]?.status === 'fulfilled' && results[0].value) viewer.setPreview(results[0].value);
    } catch {
      scanMissing = true;
    }
    try {
      if (results[1]?.status === 'fulfilled') viewer.setCadPreview(results[1].value);
    } catch {
      cadMissing = true;
      viewer.clearCadPreview?.();
    }
    deps.restoreEvidence(candidate);

    if (scanMissing || cadMissing) {
      deps.setFeedback(cadMissing ? 'viewer.previewFailed' : 'viewer.scanPreviewFailed', async () => {
        if (isCurrent()) await loadCandidatePreviews(candidate, projectId, candidateId, isSelected);
      });
      deps.bindText(deps.element('wizard-saved-status'), () => deps.translate(
        'app.loadSavedCandidatePreviews.model.loaded.for.review', {
          p1: scanMissing ? deps.translate('app.loadSavedCandidatePreviews.the.original.scan.could.not.be.loaded') : '',
          p2: cadMissing ? deps.translate('app.loadSavedCandidatePreviews.the.model.s.3d.preview.could.not.be') : '',
        },
      ));
    } else {
      deps.setFeedback();
    }
  };
}

export function createCandidateModelPreviewLoader(deps: CandidateModelPreviewDependencies) {
  return async function loadModelPreview(
    projectId: string,
    candidateId: string,
    stillSelected: () => boolean = () => true,
  ): Promise<unknown | null> {
    const projectGeneration = deps.projectGeneration();
    const candidateGeneration = deps.candidateGeneration();
    const generation = deps.beginPreview();
    const isCurrent = (): boolean => generation === deps.previewGeneration()
      && deps.projectId() === projectId
      && deps.projectGeneration() === projectGeneration
      && deps.candidateGeneration() === candidateGeneration
      && stillSelected();
    try {
      const preview = await deps.requestPreview(projectId, candidateId);
      if (!isCurrent()) return null;
      const viewer = await deps.waitForViewer();
      if (!isCurrent()) return null;
      viewer.setCadPreview(preview);
      const candidate = deps.currentCandidate();
      if (candidate?.candidate_id === candidateId) deps.restoreEvidence(candidate);
      deps.setFeedback();
      return preview;
    } catch {
      if (isCurrent()) {
        deps.clearCadPreview();
        deps.setFeedback('viewer.previewFailed', async () => {
          if (isCurrent()) await loadModelPreview(projectId, candidateId, stillSelected);
        });
      }
      return null;
    }
  };
}
