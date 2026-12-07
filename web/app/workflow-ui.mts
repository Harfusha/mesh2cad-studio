import {
  deriveWorkflowForScale,
  isEstimatedScaleReference,
  nextAction,
  type WorkflowReadiness,
  type WorkflowState,
} from './workflow.mjs';

export function deriveWorkflowReadinessFromStudio(document: Document, state: WorkflowState): WorkflowReadiness {
  const scaleInput = document.querySelector<HTMLInputElement>('#wizard-scale-input');
  const scaleReference = document.querySelector<HTMLInputElement>('#wizard-scale-reference');
  const customScalePanel = document.getElementById('wizard-custom-scale-panel');
  return deriveWorkflowForScale(state, {
    value: scaleInput?.value,
    reference: scaleReference?.value,
    unitPresetSelected: Boolean(document.querySelector('.scale-preset-btn[aria-pressed="true"]')),
    customScaleVisible: Boolean(customScalePanel && !customScalePanel.hidden),
  }, isEstimatedScaleReference);
}

export interface WorkflowUiState {
  reconstructionJob?: { status?: string } | null;
  workflowBusy?: boolean;
}

export interface WorkflowUiDependencies {
  workflow: WorkflowReadiness;
  currentStep: number;
  reconstructionJobTitles: ReadonlyMap<string, string>;
  reconstructionJob?: WorkflowUiState['reconstructionJob'];
  workflowBusy?: boolean;
  element: (id: string) => HTMLElement | null;
  translate: (key: string, values?: Record<string, string | number>) => string;
  bindText: (element: Element | null | undefined, text: () => string) => void;
  bindAttribute: (element: Element | null | undefined, name: string, text: () => string) => void;
}

type StudioWorkflowState = Omit<WorkflowState, 'asset'> & {
  asset?: (NonNullable<WorkflowState['asset']> & {
    original_name?: string;
    scale_mm_per_source_unit?: number | null;
  }) | null;
};

export interface StudioWorkflowDependencies extends Omit<WorkflowUiDependencies, 'workflow'> {
  document: Document;
  state: StudioWorkflowState;
  locale(): string;
  designIntentEnabled(): boolean;
}

export function renderStudioWorkflowState(deps: StudioWorkflowDependencies): void {
  const workflow = deriveWorkflowReadinessFromStudio(deps.document, deps.state);
  const preflight = deps.element('wizard-build-preflight');
  if (preflight) {
    preflight.hidden = deps.currentStep !== 3 || !workflow.calibrated;
    const scale = Number(deps.state.asset?.scale_mm_per_source_unit);
    deps.bindText(deps.element('wizard-build-source'), () => String(deps.state.asset?.original_name || deps.translate('workflow.preflightScan')));
    deps.bindText(deps.element('wizard-build-scale'), () => Number.isFinite(scale) && scale > 0
      ? deps.translate('workflow.preflightScaleValue', { scale: scale.toLocaleString(deps.locale(), { maximumSignificantDigits: 6 }) })
      : deps.translate('workflow.preflightConfirmed'));
    deps.bindText(deps.element('wizard-build-mode'), () => deps.translate(
      deps.designIntentEnabled() ? 'workflow.preflightStandard' : 'workflow.preflightAutomatic',
    ));
  }
  renderWorkflowState({
    workflow,
    currentStep: deps.currentStep,
    reconstructionJobTitles: deps.reconstructionJobTitles,
    reconstructionJob: deps.state.reconstructionJob,
    workflowBusy: deps.state.workflowBusy === true,
    element: deps.element,
    translate: key => deps.translate(key),
    bindText: deps.bindText,
    bindAttribute: deps.bindAttribute,
  });
}

export interface WorkflowStepNavigatorDependencies {
  currentStep: () => number;
  setCurrentStep: (step: number) => void;
  document: Pick<Document, 'body' | 'activeElement'>;
  element: (id: string) => HTMLElement | null;
  setWorkspaceStage: (step: number) => void;
  renderWorkflowState: () => void;
  renderWorkflowFeedback: () => void;
}

export function createWorkflowStepNavigator(deps: WorkflowStepNavigatorDependencies): (step: unknown) => void {
  return (requestedStep) => {
    if (typeof requestedStep !== 'number' || !Number.isInteger(requestedStep) || requestedStep < 1 || requestedStep > 4) return;
    const previousStep = deps.currentStep();
    const previousView = deps.element(`wizard-step-${previousStep}`);
    const moveFocus = requestedStep !== previousStep && deps.document.body.dataset['studioView'] === 'workspace' &&
      Boolean(previousView?.contains(deps.document.activeElement));
    deps.setCurrentStep(requestedStep);
    for (let step = 1; step <= 4; step += 1) {
      const view = deps.element(`wizard-step-${step}`);
      if (view) view.hidden = step !== requestedStep;
    }
    deps.setWorkspaceStage(requestedStep);
    deps.renderWorkflowState();
    deps.renderWorkflowFeedback();
    if (moveFocus) deps.element('workflow-stage-title')?.focus({ preventScroll: true });
  };
}

export function renderWorkflowState({
  workflow,
  currentStep,
  reconstructionJobTitles,
  reconstructionJob,
  workflowBusy = false,
  element,
  translate,
  bindText,
  bindAttribute,
}: WorkflowUiDependencies): void {
  if (!Number.isInteger(currentStep) || currentStep < 1 || currentStep > 4) return;

  for (let step = 1; step <= 4; step += 1) {
    const node = element(`step-node-${step}`);
    if (!node) continue;
    node.classList.toggle('active', step === currentStep);
    node.classList.toggle('completed', workflow.completed[step - 1] === true);
    const reason = workflow.stageReasons[step - 1];
    node.setAttribute('aria-disabled', String(Boolean(reason)));
    bindAttribute(node, 'title', () => translate(reason || `workflow.stage${step}`));
    if (step === currentStep) node.setAttribute('aria-current', 'step');
    else node.removeAttribute('aria-current');
  }

  const stageTitle = currentStep === 3
    ? reconstructionJobTitles.get(workflow.jobStatus) || (workflow.processing ? 'workflow.buildingTitle' : 'workflow.heading3')
    : `workflow.heading${currentStep}`;
  const stageTitleElement = element('workflow-stage-title');
  if (stageTitleElement) bindText(stageTitleElement, () => translate(stageTitle));
  const helpKey = ['workflow.importHelp', 'workflow.prepareHelp', 'workflow.buildHelp', 'workflow.reviewHelp'][currentStep - 1];
  const helpElement = element('workflow-stage-help');
  if (helpElement && helpKey) {
    helpElement.hidden = currentStep === 3 && workflow.failed;
    bindText(helpElement, () => translate(helpKey));
  }

  const next = nextAction(workflow, currentStep);
  const nextDescription = element('workflow-next-description');
  if (nextDescription && helpKey) bindText(nextDescription, () => translate(next.reason || helpKey));
  const nextButton = element('workflow-next-action') as HTMLButtonElement | null;
  if (nextButton) {
    bindText(nextButton, () => translate(next.key));
    nextButton.dataset['action'] = next.action;
    nextButton['disabled'] = next.disabled === true;
    nextButton.hidden = (currentStep === 1 && !workflow.hasScan) || currentStep === 2 || currentStep === 4 ||
      (currentStep === 3 && next.action !== 'capability');
    const nextContainer = element('workflow-next');
    if (nextContainer) nextContainer.hidden = nextButton.hidden;
  }

  const prepare = element('wizard-prepare-btn') as HTMLButtonElement | null;
  if (prepare) {
    prepare.disabled = !workflow.canPrepare;
    bindText(prepare, () => translate(workflow.multiple ? 'workflow.prepareMultiple' : workflow.calibrated ? 'workflow.continueBuild' : 'workflow.confirmScale'));
  }
  const build = element('wizard-run-btn') as HTMLButtonElement | null;
  if (build) {
    build.disabled = !workflow.canBuild;
    const label = build.querySelector('span') || build;
    bindText(label, () => translate(workflow.failed ? 'workflow.retry' : 'workflow.build'));
  }

  const buildIntro = element('wizard-build-intro');
  if (buildIntro) buildIntro.hidden = workflow.processing || workflow.paused || workflow.failed ||
    (currentStep === 3 && next.action === 'capability');
  const buildProgress = element('wizard-build-progress');
  if (buildProgress) buildProgress.hidden = !reconstructionJob && !workflowBusy;
  const retry = element('wizard-reconstruction-retry') as HTMLButtonElement | null;
  if (retry) {
    const newlyFailed = workflow.failed && retry.hidden;
    retry.hidden = !workflow.failed;
    retry.disabled = !workflow.canBuild;
    if (newlyFailed) {
      const details = element('wizard-build-stage-details') as HTMLDetailsElement | null;
      if (details) details.open = true;
    }
  }
  const viewerEmpty = element('viewer-empty-state');
  if (viewerEmpty) viewerEmpty.hidden = workflow.hasScan || workflow.hasCandidate;
}
