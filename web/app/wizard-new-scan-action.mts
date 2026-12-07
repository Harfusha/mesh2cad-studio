import { parseProjectAssets } from './project-library.mjs';
import type { StudioAsset } from './studio-state.mjs';

interface WizardNewScanDependencies {
  projectId(): string | undefined;
  selectionGeneration(): number;
  savedGeneration(): number;
  currentProjectId(): string | undefined;
  setWizardStep(step: number): void;
  clearFile(): void;
  readAssets(projectId: string): Promise<unknown>;
  setScans(assets: readonly StudioAsset[]): void;
  showSavedScans(visible: boolean): void;
  disableOpenScan(): void;
}

export function createWizardNewScanAction(deps: WizardNewScanDependencies) {
  return async function newScan(): Promise<void> {
    deps.clearFile();
    deps.setWizardStep(1);
    const projectId = deps.projectId();
    const selectionGeneration = deps.selectionGeneration();
    const savedGeneration = deps.savedGeneration();
    if (!projectId) return;

    const assets = parseProjectAssets(await deps.readAssets(projectId));
    if (selectionGeneration !== deps.selectionGeneration() || savedGeneration !== deps.savedGeneration()
      || deps.currentProjectId() !== projectId) return;
    deps.setScans(assets);
    deps.showSavedScans(assets.length > 0);
    deps.disableOpenScan();
  };
}
