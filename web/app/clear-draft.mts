export interface DraftUiState {
  proposal: unknown | null;
  candidate: unknown | null;
  designProposal: unknown | null;
  cleanWorkflow: unknown | null;
}

export interface DraftCleaningState {
  axisOrigin: unknown;
  axisDirection: unknown;
  crossNormals: unknown;
  basePlanePoint: unknown;
  basePlaneNormal: unknown;
  exclusions: unknown[];
}

export interface ClearDraftDependencies {
  state: DraftUiState;
  cleaning: DraftCleaningState;
  incrementDesignGeneration(): void;
  incrementExportHubGeneration(): void;
  element(id: string): HTMLElement | null;
  valueControl(id: 'da-mounts' | 'hub-code-editor'): HTMLInputElement | HTMLTextAreaElement | null;
  checkbox(id: 'da-build-confirm' | 'da-unknown-ack' | 'unlock-edited' | 'rebuild-confirm' | 'clean-confirm-faces' | 'clean-confirm'): HTMLInputElement | null;
  disabledControl(id: 'hub-export-step' | 'hub-export-stl' | 'hub-export-dxf' | 'hub-export-script' | 'hub-copy-script'): { disabled: boolean } | null;
  bindText(element: Element | null, render: () => string): void;
  translate(key: string): string;
  translatedOption(label: () => string, value: string): HTMLOptionElement;
  controls(): void;
}

export function clearDraft(dependencies: ClearDraftDependencies): void {
  const {
    state, cleaning, incrementDesignGeneration, incrementExportHubGeneration,
    element, valueControl, checkbox, disabledControl, bindText, translate, translatedOption, controls,
  } = dependencies;
  incrementDesignGeneration();
  incrementExportHubGeneration();
  state.proposal = null;
  state.candidate = null;
  state.designProposal = null;
  state.cleanWorkflow = null;

  const modelIdentity = element('wizard-model-identity');
  if (modelIdentity) modelIdentity.hidden = true;
  bindText(element('da-report'), () => translate('app.clearDraft.no.proposal.loaded.yet'));
  const mounts = valueControl('da-mounts');
  if (mounts) mounts.value = '';
  for (const id of ['da-build-confirm', 'da-unknown-ack', 'unlock-edited', 'rebuild-confirm'] as const) {
    const control = checkbox(id);
    if (control) control.checked = false;
  }
  bindText(element('da-validation'), () => translate('app.clearDraft.confirm.the.proposal.before.creating.cad'));
  element('da-downloads')?.replaceChildren();
  element('candidate-list')?.replaceChildren(translatedOption(() => translate('app.clearDraft.choose.a.saved.model'), ''));
  element('rebuild-params')?.replaceChildren();
  bindText(element('lineage'), () => translate('app.clearDraft.history.has.not.been.loaded'));
  bindText(element('proposal'), () => translate('app.clearDraft.no.proposal.loaded'));
  element('params')?.replaceChildren();
  bindText(element('clean-review'), () => translate('app.clearDraft.choose.a.project.and.scans.first'));

  for (const id of ['clean-backend-details', 'clean-comparison', 'clean-mask-controls', 'clean-confirm-wrap']) {
    const panel = element(id);
    if (panel) panel.hidden = true;
  }
  element('clean-mask-controls')?.replaceChildren();
  const confirmFaces = checkbox('clean-confirm-faces');
  if (confirmFaces) confirmFaces.checked = false;
  const confirm = checkbox('clean-confirm');
  if (confirm) confirm.checked = false;
  element('clean-download')?.replaceChildren();
  cleaning.axisOrigin = null;
  cleaning.axisDirection = null;
  cleaning.crossNormals = null;
  cleaning.basePlanePoint = null;
  cleaning.basePlaneNormal = null;
  cleaning.exclusions = [];
  bindText(element('validation'), () => translate('app.clearDraft.validation.has.not.run.yet'));
  element('downloads')?.replaceChildren();

  const exportHub = element('pro-export-hub');
  if (exportHub) exportHub.hidden = true;
  const editor = valueControl('hub-code-editor');
  if (editor) editor.value = '';
  const scriptResult = element('hub-review-script-result');
  if (scriptResult) {
    scriptResult.hidden = true;
    scriptResult.onclick = null;
  }
  bindText(element('hub-code-status'), () => '');
  const deviationBadge = element('hub-code-deviation-badge');
  if (deviationBadge) {
    bindText(deviationBadge, () => '');
    deviationBadge.className = 'hub-code-deviation-badge';
    deviationBadge.hidden = true;
  }
  for (const id of ['hub-export-step', 'hub-export-stl', 'hub-export-dxf', 'hub-export-script', 'hub-copy-script'] as const) {
    const control = disabledControl(id);
    if (control) control.disabled = true;
  }
  for (const id of ['metric-extents', 'metric-volume']) bindText(element(id), () => '—');
  controls();
}
