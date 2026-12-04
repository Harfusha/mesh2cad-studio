export interface ProjectOverviewItem {
  id: string;
  name?: string;
  revision?: number;
  created_at?: string;
}
interface ValidProjectOverviewItem extends ProjectOverviewItem { name: string }

interface ProjectOverviewDependencies {
  document: Document;
  list(): HTMLElement | null;
  status(): HTMLElement | null;
  search(): HTMLInputElement | null;
  clearButton(): HTMLElement | null;
  onboarding?(): HTMLElement | null;
  projectsRefreshPending(): boolean;
  currentProjectId(): string | undefined;
  filterProjects(projects: unknown, query: string): unknown[];
  projectChoiceName(project: ProjectOverviewItem): string;
  bindText(target: Element, render: () => string): void;
  bindAttribute(target: Element, name: string, render: () => string): void;
  translate(key: string, values?: Record<string, string | number>): string;
  intlLocale(): string;
  syncProjectActions(): void;
  openProject(id: string, options: { enterWorkspace: true }): Promise<boolean>;
}

export function createProjectOverviewRenderer(deps: ProjectOverviewDependencies) {
  return function renderProjectsOverview(projects: readonly ProjectOverviewItem[]): void {
    const list = deps.list();
    const status = deps.status();
    if (!list || !status) return;
    const search = deps.search();
    const query = search?.value.trim() ?? "";
    if (search) search.disabled = projects.length === 0 && !query;
    const onboarding = deps.onboarding?.();
    if (onboarding) onboarding.hidden = deps.projectsRefreshPending() || projects.length > 0 || Boolean(query);
    const matching = deps.filterProjects(projects, query).map((value: unknown): ValidProjectOverviewItem => {
      if (typeof value !== "object" || value === null || Array.isArray(value)) {
        throw new TypeError("Project overview item must be an object.");
      }
      const project = value as Record<string, unknown>;
      if (typeof project["id"] !== "string" || typeof project["name"] !== "string") {
        throw new TypeError("Project overview item is missing its ID or name.");
      }
      return value as ValidProjectOverviewItem;
    })
      .sort((left, right) => (Date.parse(right.created_at ?? "") || 0) - (Date.parse(left.created_at ?? "") || 0));
    const focusedProject = deps.document.activeElement?.getAttribute("data-open-project") ?? undefined;
    list.replaceChildren();
    deps.bindText(status, () => deps.projectsRefreshPending() ? deps.translate("home.refreshing") : query
      ? deps.translate(matching.length ? "home.matches" : "home.noMatches", { count: matching.length, total: projects.length, query })
      : projects.length ? deps.translate("app.renderProjectsOverview.saved.projects", { p1: projects.length })
        : deps.translate("app.renderProjectsOverview.no.projects.yet.create.a.project.and.add"));
    const clearButton = deps.clearButton();
    if (clearButton) clearButton.hidden = !query;
    for (const project of matching) {
      const card = deps.document.createElement("article");
      card.className = "projects-overview-card";
      card.dataset["projectId"] = project.id;
      const identity = deps.document.createElement("div");
      identity.className = "project-card-identity";
      const title = deps.document.createElement("h3");
      deps.bindText(title, () => deps.projectChoiceName(project));
      identity.append(title);
      if (project.id === deps.currentProjectId()) {
        const badge = deps.document.createElement("span");
        badge.className = "project-current-badge";
        deps.bindText(badge, () => deps.translate("home.currentProject"));
        identity.append(badge);
      }
      const created = Date.parse(project.created_at ?? "");
      if (Number.isFinite(created) && project.created_at) {
        const detail = deps.document.createElement("p");
        const date = deps.document.createElement("time");
        date.dateTime = project.created_at;
        deps.bindText(date, () => deps.translate("home.created", {
          date: new Intl.DateTimeFormat(deps.intlLocale(), { dateStyle: "medium" }).format(created),
        }));
        detail.append(date);
        identity.append(detail);
      }
      const open = deps.document.createElement("button");
      open.type = "button";
      open.dataset["openProject"] = project.id;
      open.dataset["projectName"] = project.name;
      deps.bindAttribute(open, "aria-label", () => deps.translate("app.renderProjectsOverview.open.project.2797e6", {
        p1: deps.projectChoiceName(project),
      }));
      open.className = "quiet-button";
      open.onclick = () => { void deps.openProject(project.id, { enterWorkspace: true }); };
      card.append(identity, open);
      list.append(card);
    }
    deps.syncProjectActions();
    if (focusedProject) {
      const button = [...list.querySelectorAll<HTMLButtonElement>("[data-open-project]")]
        .find(item => item.dataset["openProject"] === focusedProject);
      button?.focus({ preventScroll: true });
    }
  };
}
