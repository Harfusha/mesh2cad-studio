interface ResumeQuestion { status: string; [field: string]: unknown }
export interface ProjectResumeSnapshot {
  projectId: string;
  assets: unknown[];
  candidates: unknown[];
  workflows: unknown[];
  questions: ResumeQuestion[];
}

interface ResumeGroup { key: string; count: number; target: string }
interface ProjectResumeDependencies {
  document: Document;
  panel(): HTMLElement | null;
  actions(): HTMLElement | null;
  savedSnapshot(): unknown;
  setSavedSnapshot(snapshot: unknown): void;
  currentProjectId(): string | undefined;
  hasWorkspaceContent(): boolean;
  pendingAlignments(workflows: readonly unknown[]): number;
  pendingEdits(workflows: readonly unknown[]): number;
  bindText(target: Element, render: () => string): void;
  translate(key: string, values?: Record<string, string | number>): string;
  editorWorkspace(): HTMLElement | null;
  sourcesToggle(): HTMLElement | null;
  savedProjects(): HTMLDetailsElement | null;
  target(id: string): HTMLElement | null;
}

export function parseProjectResumeSnapshot(value: unknown): ProjectResumeSnapshot | null {
  if (value === null || value === undefined) return null;
  if (typeof value !== "object" || Array.isArray(value)) throw new TypeError("Project resume snapshot must be an object.");
  const snapshot = value as Record<string, unknown>;
  if (typeof snapshot["projectId"] !== "string" || !Array.isArray(snapshot["assets"])
    || !Array.isArray(snapshot["candidates"]) || !Array.isArray(snapshot["workflows"])
    || !Array.isArray(snapshot["questions"])) {
    throw new TypeError("Project resume snapshot is missing required fields.");
  }
  const questions = snapshot["questions"].map((question: unknown): ResumeQuestion => {
    if (typeof question !== "object" || question === null || Array.isArray(question)
      || typeof (question as Record<string, unknown>)["status"] !== "string") {
      throw new TypeError("Project resume question is missing its status.");
    }
    return question as ResumeQuestion;
  });
  return {
    projectId: snapshot["projectId"],
    assets: snapshot["assets"],
    candidates: snapshot["candidates"],
    workflows: snapshot["workflows"],
    questions,
  };
}

export function createProjectResumeRenderer(deps: ProjectResumeDependencies) {
  return function renderProjectResume(value: unknown = deps.savedSnapshot()): void {
    const panel = deps.panel();
    const actions = deps.actions();
    if (!panel || !actions) return;
    deps.setSavedSnapshot(value);
    const projectIdValue = typeof value === "object" && value !== null && !Array.isArray(value)
      ? (value as Record<string, unknown>)["projectId"] : undefined;
    const projectId = typeof projectIdValue === "string" ? projectIdValue : undefined;
    const current = projectId !== undefined && projectId === deps.currentProjectId();
    panel.hidden = !current || deps.hasWorkspaceContent();
    if (!current) {
      actions.replaceChildren();
      delete actions.dataset["signature"];
      return;
    }
    const snapshot = parseProjectResumeSnapshot(value);
    if (!snapshot) {
      actions.replaceChildren();
      delete actions.dataset["signature"];
      return;
    }
    const groups: ResumeGroup[] = [
      { key: "home.resumeQuestions", count: snapshot.questions.filter(question => question.status === "PENDING").length, target: "wizard-saved-questions" },
      { key: "home.resumeAlignments", count: deps.pendingAlignments(snapshot.workflows), target: "wizard-multiscan-select" },
      { key: "home.resumeEdits", count: deps.pendingEdits(snapshot.workflows), target: "wizard-cleaning-select" },
      { key: "home.resumeModels", count: snapshot.candidates.length, target: "wizard-model-select" },
      { key: "home.resumeScans", count: snapshot.assets.length, target: "wizard-scan-select" },
    ].filter(group => group.count > 0);
    panel.hidden ||= groups.length === 0;
    const signature = JSON.stringify([snapshot.projectId, groups]);
    if (actions.dataset["signature"] === signature) return;
    actions.dataset["signature"] = signature;
    actions.replaceChildren();
    for (const group of groups) {
      const button = deps.document.createElement("button");
      button.type = "button";
      button.className = "quiet-button";
      button.dataset["resumeTarget"] = group.target;
      deps.bindText(button, () => deps.translate(group.key, { count: group.count }));
      button.onclick = () => {
        if (deps.editorWorkspace()?.dataset["sourcesCollapsed"] === "true") deps.sourcesToggle()?.click();
        const savedProjects = deps.savedProjects();
        if (savedProjects) savedProjects.open = true;
        const destination = deps.target(group.target);
        const focus = destination?.matches("select")
          ? destination : destination?.querySelector<HTMLElement>("input,select,button,textarea");
        destination?.scrollIntoView({ block: "nearest" });
        focus?.focus({ preventScroll: true });
      };
      actions.append(button);
    }
  };
}
