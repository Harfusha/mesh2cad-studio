import type { ProjectSnapshot } from "./project-library.mjs";

export interface ProjectOpeningState {
  generation: number;
  pendingId: string;
}

interface ProjectSummary { id: string; name?: string; [field: string]: unknown }
interface OpenOptions { enterWorkspace?: boolean; reload?: boolean }
interface CreatedProject extends ProjectSummary { name: string; revision: number; [field: string]: unknown }

export interface ProjectCreationDependencies {
  opening: ProjectOpeningState;
  creating: { pending: boolean };
  projects(): readonly ProjectSummary[];
  createProjectRequest(name: string): Promise<unknown>;
  markProjectNameInvalid(invalid: boolean): void;
  focusProjectName(): void;
  clearProjectNameIfMatches(name: string): void;
  isProjectsView(): boolean;
  setProjectFeedback(message?: string | (() => string), kind?: string, retry?: () => unknown): void;
  setCreateFeedback(message?: string | (() => string), kind?: string): void;
  syncProjectActions(): void;
  invalidateProjectRefresh(): void;
  renderProjectChoices(projects: readonly ProjectSummary[]): void;
  applyProjectSnapshot(snapshot: ProjectSnapshot): void;
  report(message: () => string, kind?: string): void;
  enterProjectWorkspace(): void;
  refreshProjectLibrary(options: { created: true }): Promise<unknown>;
  translate(key: string): string;
  projectErrorMessage(error: unknown): string;
  openProject(id: string, options: OpenOptions): Promise<boolean>;
}

export interface ProjectOpeningDependencies {
  opening: ProjectOpeningState;
  currentProjectId(): string | undefined;
  projects(): readonly ProjectSummary[];
  setProjectSelectors(id: string): void;
  savedItemsStatus: (() => string) | null;
  readProjectSnapshot(id: string): Promise<ProjectSnapshot>;
  setProjectFeedback(message?: string | (() => string), kind?: string, retry?: () => unknown): void;
  bindSavedStatus(render: () => string): void;
  syncProjectActions(): void;
  enterProjectWorkspace(): void;
  applyProjectSnapshot(snapshot: ProjectSnapshot): void;
  translate(key: string, values: { name: string }): string;
  projectErrorMessage(error: unknown): string;
  studioView(): string | undefined;
  report(message: () => string, kind: string): void;
}

export function createProjectOpener(deps: ProjectOpeningDependencies) {
  return async function openProject(id: string, { enterWorkspace = false, reload = false }: OpenOptions = {}): Promise<boolean> {
    if (!id) return false;
    const generation = ++deps.opening.generation;
    if (!reload && deps.currentProjectId() === id) {
      deps.opening.pendingId = "";
      deps.setProjectSelectors(id);
      deps.bindSavedStatus(deps.savedItemsStatus ?? (() => ""));
      deps.setProjectFeedback();
      deps.syncProjectActions();
      if (enterWorkspace) deps.enterProjectWorkspace();
      return true;
    }
    deps.opening.pendingId = id;
    deps.syncProjectActions();
    const name = deps.projects().find(project => project.id === id)?.name || id;
    deps.setProjectFeedback(() => deps.translate("home.opening", { name }));
    deps.bindSavedStatus(() => deps.translate("home.opening", { name }));
    try {
      const snapshot = await deps.readProjectSnapshot(id);
      if (generation !== deps.opening.generation) return false;
      deps.applyProjectSnapshot(snapshot);
      deps.setProjectFeedback();
      if (enterWorkspace) deps.enterProjectWorkspace();
      return true;
    } catch (error) {
      if (generation !== deps.opening.generation) return false;
      const message = () => deps.translate("home.openFailed", { name }) + " " + deps.projectErrorMessage(error);
      deps.setProjectFeedback(message, "error", () => openProject(id, { enterWorkspace, reload }));
      deps.bindSavedStatus(message);
      deps.setProjectSelectors(deps.currentProjectId() ?? "");
      if (deps.studioView() !== "projects") deps.report(message, "error");
      return false;
    } finally {
      if (generation === deps.opening.generation) {
        deps.opening.pendingId = "";
        deps.syncProjectActions();
      }
    }
  };
}

function parseCreatedProject(value: unknown): CreatedProject {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new TypeError("Created project response must be an object.");
  }
  const project = value as Record<string, unknown>;
  if (typeof project["id"] !== "string" || project["id"].length === 0 || typeof project["name"] !== "string"
    || typeof project["revision"] !== "number" || !Number.isInteger(project["revision"]) || project["revision"] < 0) {
    throw new TypeError("Created project response is missing required fields.");
  }
  return value as CreatedProject;
}

export function createProjectCreator(deps: ProjectCreationDependencies) {
  return async function createProject(name: string, { enterWorkspace = false }: { enterWorkspace?: boolean } = {}): Promise<CreatedProject | null> {
    if (deps.creating.pending) return null;
    if (!name) {
      const message = () => deps.translate("app.createProject.enter.a.project.name");
      deps.setCreateFeedback(message, "error");
      deps.markProjectNameInvalid(true);
      if (deps.isProjectsView()) deps.focusProjectName();
      else deps.report(message, "error");
      return null;
    }
    deps.creating.pending = true;
    const generation = ++deps.opening.generation;
    deps.opening.pendingId = "";
    deps.invalidateProjectRefresh();
    deps.setProjectFeedback();
    deps.setCreateFeedback(() => deps.translate("home.creating"));
    deps.markProjectNameInvalid(false);
    deps.syncProjectActions();
    let projectSaved = false;
    let createdProject: CreatedProject | null = null;
    try {
      const response = await deps.createProjectRequest(name);
      projectSaved = true;
      createdProject = parseCreatedProject(response);
      deps.invalidateProjectRefresh();
      deps.renderProjectChoices([...deps.projects().filter(project => project.id !== createdProject?.id), createdProject]);
      if (generation === deps.opening.generation) {
        deps.applyProjectSnapshot({ project: createdProject, assets: [], candidates: [], photos: { photos: [] }, workflows: [], questions: [], reconstruction: null, job: null });
        deps.report(() => deps.translate("workflow.importHelp"));
        if (enterWorkspace) deps.enterProjectWorkspace();
      }
      deps.clearProjectNameIfMatches(name);
      deps.setCreateFeedback();
      void deps.refreshProjectLibrary({ created: true });
      return createdProject;
    } catch (error) {
      const message = () => deps.translate(projectSaved ? "home.savedOpenFailed" : "home.createFailed") + " " + deps.projectErrorMessage(error);
      deps.setCreateFeedback(message, "error");
      if (projectSaved) {
        deps.clearProjectNameIfMatches(name);
        if (createdProject) {
          const projectId = createdProject.id;
          deps.setProjectFeedback(message, "error", () => deps.openProject(projectId, { enterWorkspace: true, reload: true }));
        }
      }
      if (!deps.isProjectsView()) deps.report(message, "error");
      return null;
    } finally {
      deps.creating.pending = false;
      deps.syncProjectActions();
    }
  };
}

