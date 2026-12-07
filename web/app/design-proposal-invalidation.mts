interface DesignProposalState {
  designProposal: unknown;
}

interface Dependencies {
  state: DesignProposalState;
  advanceGeneration(): void;
  element(id: string): Element | null;
  valueControl(id: string): HTMLInputElement | HTMLTextAreaElement;
  checkbox(id: string): HTMLInputElement;
  bindText(element: Element | null, render: () => string): unknown;
  translate(key: string): string;
  clearDownloads(): void;
  controls(): void;
}

export function invalidateDesignProposal(deps: Dependencies): void {
  deps.advanceGeneration();
  deps.state.designProposal = null;
  deps.bindText(deps.element('da-report'), () => deps.translate('app.invalidateDesign.settings.changed.preview.the.proposal.again'));
  deps.valueControl('da-mounts').value = '';
  deps.checkbox('da-build-confirm').checked = false;
  deps.checkbox('da-unknown-ack').checked = false;
  deps.bindText(deps.element('da-validation'), () => deps.translate('app.invalidateDesign.changed.settings.require.a.new.proposal'));
  deps.clearDownloads();
  deps.controls();
}
