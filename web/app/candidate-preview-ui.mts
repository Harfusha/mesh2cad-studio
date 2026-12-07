import type { CandidatePreviewEvidence } from './candidate-preview.mjs';

interface PreviewViewer {
  clear?(): void;
  clearCadPreview?(): void;
  setUnknownRegions?(regions: unknown): void;
  setObservedOpenBoundaries?(boundaries: unknown): void;
  setGeometryEvidence?(evidence: unknown): void;
}

export interface CandidatePreviewUiDependencies {
  element(id: string): HTMLElement | null;
  button(id: 'viewer-preview-retry'): HTMLButtonElement;
  bindText(element: Element | null, render: () => string): unknown;
  translate(key: string): string;
  incrementGeneration(): number;
  viewer(): PreviewViewer | undefined;
  candidateUnknownRegions(document: unknown): unknown;
  candidateObservedOpenBoundaries(document: unknown): unknown;
}

function record(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

export function createCandidatePreviewUi(deps: CandidatePreviewUiDependencies) {
  function setFeedback(key: string | null = null, retry: (() => unknown) | null = null): void {
    const feedback = deps.element('viewer-preview-feedback');
    const button = deps.button('viewer-preview-retry');
    if (feedback) {
      deps.bindText(feedback, () => key ? deps.translate(key) : '');
      feedback.hidden = !key;
      feedback.dataset['kind'] = retry ? 'error' : 'info';
      feedback.setAttribute('role', retry ? 'alert' : 'status');
    }
    if (button) {
      button.hidden = !retry;
      button.onclick = retry ? () => { void retry(); } : null;
    }
  }

  function reset(): void {
    deps.incrementGeneration();
    setFeedback();
    const scriptResult = deps.element('hub-review-script-result');
    if (scriptResult) {
      scriptResult.hidden = true;
      scriptResult.onclick = null;
    }
    deps.bindText(deps.element('hub-code-status'), () => '');
  }

  function begin(clearSource = false): number {
    const generation = deps.incrementGeneration();
    const viewer = deps.viewer();
    if (clearSource) viewer?.clear?.();
    else viewer?.clearCadPreview?.();
    setFeedback('viewer.loadingModel');
    return generation;
  }

  function restoreEvidence(document: CandidatePreviewEvidence): void {
    const viewer = deps.viewer();
    const validation = record(document.validation);
    const lineage = record(document.lineage);
    viewer?.setUnknownRegions?.(deps.candidateUnknownRegions(document) || []);
    viewer?.setObservedOpenBoundaries?.(deps.candidateObservedOpenBoundaries(document) || []);
    viewer?.setGeometryEvidence?.(validation?.['geometry_evidence'] || lineage?.['geometry_evidence'] || null);
  }

  return { setFeedback, reset, begin, restoreEvidence };
}
