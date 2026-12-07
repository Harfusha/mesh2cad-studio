interface Project { id: string }

export interface ProjectMediaDependencies {
  currentProjectId(): string;
  currentProject(): Project | null;
  selectionGeneration(): number;
  readAssets(projectId: string): Promise<unknown>;
  renderAssets(assets: unknown[]): void;
  hasReferencePhotoGallery(): boolean;
  readReferencePhotos(projectId: string): Promise<unknown>;
  renderReferencePhotos(result: unknown, projectId: string): unknown[];
}

function array(value: unknown, label: string): unknown[] {
  if (!Array.isArray(value)) throw new TypeError(`${label} response must be an array.`);
  return value;
}

export function createProjectMediaLoader(deps: ProjectMediaDependencies) {
  async function refreshAssets(): Promise<unknown[]> {
    const projectId = deps.currentProjectId();
    const generation = deps.selectionGeneration();
    const assets = array(await deps.readAssets(projectId), 'Project assets');
    if (deps.currentProjectId() !== projectId || deps.selectionGeneration() !== generation) return [];
    deps.renderAssets(assets);
    return assets;
  }

  async function refreshReferencePhotos(): Promise<unknown[]> {
    const project = deps.currentProject();
    if (!project || !deps.hasReferencePhotoGallery()) return [];
    const generation = deps.selectionGeneration();
    const photos = await deps.readReferencePhotos(project.id);
    if (deps.currentProject()?.id !== project.id || deps.selectionGeneration() !== generation) return [];
    return deps.renderReferencePhotos(photos, project.id);
  }

  return { refreshAssets, refreshReferencePhotos };
}
