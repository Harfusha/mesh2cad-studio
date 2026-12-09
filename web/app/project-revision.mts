export interface ProjectRevisionProject {
  id: string;
  name: string;
  revision: number;
}

interface ProjectListElement extends Element {
  value: string;
  selectedOptions: ArrayLike<Element>;
}

interface ProjectRevisionDependencies {
  currentProject(): ProjectRevisionProject | null;
  element(id: string): Element | null;
  translate(key: string): string;
  localizedError(message: () => string): Error;
  bindText(element: Element | null, render: () => string): Element | null;
  projectChoiceLabel(project: ProjectRevisionProject): string;
}

function parseRevision(value: unknown): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) {
    throw new RangeError("Project revision must be a non-negative safe integer.");
  }
  return value;
}

export function createProjectRevisionController(deps: ProjectRevisionDependencies) {
  function revision(): number {
    const project = deps.currentProject();
    if (!project) throw deps.localizedError(() => deps.translate("app.revision.create.or.open.a.project"));
    return project.revision;
  }

  function updateRevision(value: unknown): void {
    const currentProject = deps.currentProject();
    if (!currentProject) throw new TypeError("An open project is required to update its revision.");
    const nextRevision = parseRevision(value);
    if (nextRevision < currentProject.revision) return;
    currentProject.revision = nextRevision;

    const editor = deps.element("editor-panel") as (Element & { dataset?: DOMStringMap }) | null;
    if (editor?.dataset) editor.dataset["pcvrRevision"] = String(nextRevision);
    deps.bindText(deps.element("project"), () => {
      const project = deps.currentProject();
      return project ? `${project.name}${deps.translate("copy.revision")}${nextRevision}` : "";
    });

    const projectList = deps.element("project-list") as ProjectListElement | null;
    const selected = projectList?.selectedOptions[0];
    if (selected && projectList.value === currentProject.id) {
      deps.bindText(selected, () => deps.projectChoiceLabel(deps.currentProject() ?? currentProject));
    }
  }

  return { revision, updateRevision };
}
