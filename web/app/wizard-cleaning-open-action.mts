export interface WizardCleaningOpenDependencies {
  workflowId(): string;
  projectId(): string | undefined;
  generation(): number;
  nextGeneration(): number;
  openAdvancedTools(): void;
  openCleaningPanel(): void;
  restore(workflowId: string): Promise<void>;
  scrollCleaningPanel(): void;
  missingSelectionError(): Error;
}

export function createWizardCleaningOpenAction(deps: WizardCleaningOpenDependencies): () => Promise<void> {
  return async () => {
    const workflowId = deps.workflowId();
    const projectId = deps.projectId();
    if (!projectId || !workflowId) throw deps.missingSelectionError();

    const generation = deps.nextGeneration();
    deps.openAdvancedTools();
    deps.openCleaningPanel();
    await deps.restore(workflowId);
    if (generation === deps.generation() && deps.projectId() === projectId) deps.scrollCleaningPanel();
  };
}
