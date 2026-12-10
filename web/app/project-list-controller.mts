export interface ProjectListItem { id: string; name?: string; [field: string]: unknown }

export interface ProjectListRefreshState {
  generation: number;
  pending: boolean;
}

interface ProjectSelect {
  value: string;
  replaceChildren(...options: unknown[]): void;
  add(option: unknown): void;
}

interface ProjectListDependencies {
  state: { projects: ProjectListItem[] };
  refresh: ProjectListRefreshState;
  readProjectList(): Promise<unknown>;
  selectors(): { list: ProjectSelect; saved: ProjectSelect };
  translatedOption(render: () => string, value: string): unknown;
  translate(key: string): string;
  projectChoiceName(project: ProjectListItem): string;
  projectChoiceLabel(project: ProjectListItem): string;
  renderProjectsOverview(projects: readonly ProjectListItem[]): void;
  setProjectFeedback(message?: string | (() => string), kind?: string, retry?: () => unknown): number;
  isProjectFeedbackCurrent(generation: number): boolean;
  projectErrorMessage(error: unknown): string;
}

export function parseProjectList(value: unknown): ProjectListItem[] {
  if (!Array.isArray(value)) throw new TypeError("Project list response must be an array.");
  return value.map((item: unknown) => {
    if (typeof item !== "object" || item === null || Array.isArray(item)) {
      throw new TypeError("Project list item must be an object.");
    }
    const project = item as Record<string, unknown>;
    if (typeof project["id"] !== "string" || project["id"].length === 0
      || typeof project["name"] !== "string") {
      throw new TypeError("Project list item is missing its ID or name.");
    }
    return project as ProjectListItem;
  });
}

export function createProjectListController(deps: ProjectListDependencies) {
  const inFlight = new Map<number, number>();
  let epoch = 0;
  let appliedGeneration = deps.refresh.generation;

  function renderProjectChoices(list: ProjectListItem[]): void {
    deps.state.projects = list;
    const { list: menu, saved } = deps.selectors();
    const selected = menu.value;
    const savedSelected = saved.value;
    menu.replaceChildren(deps.translatedOption(() => deps.translate("app.refreshProjects.choose.a.saved.project"), ""));
    saved.replaceChildren(deps.translatedOption(() => deps.translate("ui.option.choose.a.project"), ""));
    for (const project of list) {
      menu.add(deps.translatedOption(() => deps.projectChoiceLabel(project), project.id));
      saved.add(deps.translatedOption(() => deps.projectChoiceName(project), project.id));
    }
    if (list.some(project => project.id === selected)) menu.value = selected;
    if (list.some(project => project.id === savedSelected)) saved.value = savedSelected;
    deps.renderProjectsOverview(list);
  }

  async function refreshProjects(): Promise<ProjectListItem[]> {
    const generation = ++deps.refresh.generation;
    const requestEpoch = epoch;
    inFlight.set(requestEpoch, (inFlight.get(requestEpoch) ?? 0) + 1);
    deps.refresh.pending = true;
    deps.renderProjectsOverview(deps.state.projects);
    try {
      const list = parseProjectList(await deps.readProjectList());
      if (requestEpoch === epoch && generation >= appliedGeneration) {
        appliedGeneration = generation;
        renderProjectChoices(list);
        return list;
      }
      return deps.state.projects;
    } finally {
      const remaining = (inFlight.get(requestEpoch) ?? 1) - 1;
      if (remaining === 0) inFlight.delete(requestEpoch);
      else inFlight.set(requestEpoch, remaining);
      if (requestEpoch === epoch) {
        deps.refresh.pending = remaining > 0;
        deps.renderProjectsOverview(deps.state.projects);
      }
    }
  }

  function invalidateProjectRefresh(): void {
    epoch++;
    appliedGeneration = ++deps.refresh.generation;
    deps.refresh.pending = false;
  }

  async function refreshProjectLibrary({ created = false }: { created?: boolean } = {}): Promise<void> {
    const expected = deps.refresh.generation + 1;
    const feedbackGeneration = deps.setProjectFeedback(() => deps.translate("home.refreshing"));
    try {
      await refreshProjects();
      if (expected === deps.refresh.generation && deps.isProjectFeedbackCurrent(feedbackGeneration)) deps.setProjectFeedback();
    } catch (error) {
      if (expected !== deps.refresh.generation || !deps.isProjectFeedbackCurrent(feedbackGeneration)) return;
      const message = () => `${deps.translate(created ? "home.savedRefreshFailed" : "home.refreshFailed")} ${deps.projectErrorMessage(error)}`;
      deps.setProjectFeedback(message, "error", () => refreshProjectLibrary({ created }));
    }
  }

  return { renderProjectChoices, refreshProjects, refreshProjectLibrary, invalidateProjectRefresh };
}
