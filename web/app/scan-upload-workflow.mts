import type { ScanFileUploadResult, ScanProject, ScanUploadFile } from "./scan-file-uploader.mjs";

export interface SingleScanUploadWorkflowDependencies {
  nextGeneration(): number;
  currentGeneration(): number;
  currentProjectId(): string | null;
  projectSelectionGeneration(): number;
  currentAssetId(): string | null;
  run(action: () => Promise<void>, shouldReport: () => boolean): Promise<void>;
  upload(
    file: ScanUploadFile,
    isCurrent: () => boolean,
    onProjectCreated: (project: ScanProject) => void,
  ): Promise<ScanFileUploadResult | null>;
  onProjectCreated(project: ScanProject): void;
  start(file: ScanUploadFile, generation: number): void;
  render(file: ScanUploadFile, result: ScanFileUploadResult): void;
  clear(generation: number): void;
}

export function createSingleScanUploadHandler(dependencies: SingleScanUploadWorkflowDependencies) {
  return (file: ScanUploadFile): Promise<void> => {
    const generation = dependencies.nextGeneration();
    let projectId = dependencies.currentProjectId();
    let projectGeneration = dependencies.projectSelectionGeneration();
    const isCurrent = (): boolean => generation === dependencies.currentGeneration()
      && projectGeneration === dependencies.projectSelectionGeneration()
      && (projectId ? dependencies.currentProjectId() === projectId : !dependencies.currentProjectId());

    return dependencies.run(async () => {
      dependencies.start(file, generation);
      const result = await dependencies.upload(file, isCurrent, project => {
        dependencies.onProjectCreated(project);
        projectId = project.id;
        projectGeneration = dependencies.projectSelectionGeneration();
      });
      if (!result || !isCurrent() || dependencies.currentAssetId() !== result.asset.asset_id) return;
      dependencies.render(file, result);
    }, isCurrent).finally(() => dependencies.clear(generation));
  };
}
