import type { ProjectChoice } from "./project-choice.mjs";

interface ProjectActionDependencies {
  document: Document;
  projectCreatePending(): boolean;
  projectsRefreshPending(): boolean;
  pendingProjectId(): string;
  currentProjectId(): string | undefined;
  projects(): readonly ProjectChoice[];
  projectChoiceName(project: ProjectChoice): string;
  bindText(target: Element, render: () => string): void;
  bindAttribute(target: Element, name: string, render: () => string): void;
  translate(key: string, values?: Record<string, string | number>): string;
}

export function createProjectActionSynchronizer(deps: ProjectActionDependencies) {
  return function syncProjectActions(): void {
    const creating = deps.projectCreatePending();
    const refreshing = deps.projectsRefreshPending();
    const pendingProjectId = deps.pendingProjectId();
    deps.document.getElementById("projects-overview-create")?.setAttribute("aria-busy", String(creating));
    for (const id of ["projects-overview-name", "projects-overview-submit", "create", "project-list", "wizard-project-select"]) {
      deps.document.getElementById(id)?.toggleAttribute("disabled", creating);
    }
    const submit = deps.document.getElementById("projects-overview-submit");
    if (submit) deps.bindText(submit, () => deps.translate(creating ? "home.creating" : "home.create"));
    for (const id of ["projects-overview-refresh", "refresh-projects"]) {
      deps.document.getElementById(id)?.toggleAttribute("disabled", refreshing);
    }
    deps.document.getElementById("projects-overview-list")?.setAttribute(
      "aria-busy", String(refreshing || Boolean(pendingProjectId)),
    );
    for (const button of deps.document.querySelectorAll<HTMLButtonElement>("[data-open-project]")) {
      const id = button.dataset["openProject"];
      const opening = id === pendingProjectId;
      const current = id === deps.currentProjectId();
      const projectName = button.dataset["projectName"] ?? id ?? "";
      const project = deps.projects().find(item => item.id === id) ?? { id: id ?? "", name: projectName };
      button.disabled = creating || opening;
      button.closest("article")?.setAttribute("aria-busy", String(opening));
      deps.bindText(button, () => opening
        ? deps.translate("home.opening", { name: deps.projectChoiceName(project) })
        : deps.translate(current ? "home.returnToWorkspace" : "app.renderProjectsOverview.open.project"));
      deps.bindAttribute(button, "aria-label", () => opening
        ? deps.translate("home.opening", { name: projectName })
        : current
          ? `${deps.translate("home.returnToWorkspace")} · ${projectName}`
          : deps.translate("app.renderProjectsOverview.open.project.2797e6", { p1: projectName }));
    }
  };
}
