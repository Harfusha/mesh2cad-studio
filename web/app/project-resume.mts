interface ResumeQuestion { status: string; [field: string]: unknown }
export interface ProjectResumeSnapshot {
  projectId: string;
  assets: unknown[];
  candidates: unknown[];
  workflows: unknown[];
  questions: ResumeQuestion[];
}

interface ResumeGroup { key: string; count: number; target: string }
export type AdaptiveWorkflowAction = "pause" | "resume" | "cancel";
interface AdaptiveWorkflowControl { workflowId: string; actions: AdaptiveWorkflowAction[] }
interface ProjectResumeDependencies {
  document: Document;
  panel(): HTMLElement | null;
  actions(): HTMLElement | null;
  savedSnapshot(): unknown;
  setSavedSnapshot(snapshot: unknown): void;
  currentProjectId(): string | undefined;
  hasWorkspaceContent(): boolean;
  controlWorkflow(projectId: string, workflowId: string, action: AdaptiveWorkflowAction): void;
  pendingAlignments(workflows: readonly unknown[]): number;
  pendingEdits(workflows: readonly unknown[]): number;
  bindText(target: Element, render: () => string): void;
  translate(key: string, values?: Record<string, string | number>): string;
  editorWorkspace(): HTMLElement | null;
  sourcesToggle(): HTMLElement | null;
  savedProjects(): HTMLDetailsElement | null;
  target(id: string): HTMLElement | null;
}

const ADAPTIVE_ACTION_KEYS: Record<AdaptiveWorkflowAction, string> = {
  pause: "home.adaptiveWorkflowPause",
  resume: "home.adaptiveWorkflowResume",
  cancel: "home.adaptiveWorkflowCancel",
};

function adaptiveWorkflowControls(workflows: readonly unknown[]): AdaptiveWorkflowControl[] {
  const controls: AdaptiveWorkflowControl[] = [];
  for (const value of workflows) {
    if (typeof value !== "object" || value === null || Array.isArray(value)) continue;
    const workflow = value as Record<string, unknown>;
    const payload = typeof workflow["payload"] === "object" && workflow["payload"] !== null
      && !Array.isArray(workflow["payload"]) ? workflow["payload"] as Record<string, unknown> : null;
    if (workflow["type"] !== "ADAPTIVE_RECONSTRUCTION"
      && payload?.["mode"] !== "ADAPTIVE_RECONSTRUCTION") continue;
    const workflowId = workflow["id"];
    if (typeof workflowId !== "string" || workflowId.length === 0) continue;
    let actions: AdaptiveWorkflowAction[];
    switch (workflow["status"]) {
      case "RUNNING": actions = ["pause", "cancel"]; break;
      case "QUEUED":
      case "PAUSE_REQUESTED":
      case "PAUSED":
      case "INTERRUPTED":
      case "WAITING_FOR_INPUT":
      case "REVIEW_REQUIRED": actions = ["cancel"]; break;
      default: actions = [];
    }
    if (workflow["status"] === "PAUSED" || workflow["status"] === "INTERRUPTED")
      actions.unshift("resume");
    if (actions.length > 0) controls.push({ workflowId, actions });
  }
  return controls;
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
    panel.hidden = !current;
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
    const adaptiveControls = adaptiveWorkflowControls(snapshot.workflows);
    panel.hidden = deps.hasWorkspaceContent() && adaptiveControls.length === 0;
    const groups: ResumeGroup[] = [
      { key: "home.resumeQuestions", count: snapshot.questions.filter(question => question.status === "PENDING").length, target: "wizard-saved-questions" },
      { key: "home.resumeAlignments", count: deps.pendingAlignments(snapshot.workflows), target: "wizard-multiscan-select" },
      { key: "home.resumeEdits", count: deps.pendingEdits(snapshot.workflows), target: "wizard-cleaning-select" },
      { key: "home.resumeModels", count: snapshot.candidates.length, target: "wizard-model-select" },
      { key: "home.resumeScans", count: snapshot.assets.length, target: "wizard-scan-select" },
    ].filter(group => group.count > 0);
    panel.hidden ||= groups.length === 0 && adaptiveControls.length === 0;
    const signature = JSON.stringify([snapshot.projectId, groups, adaptiveControls]);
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
    for (const [index, control] of adaptiveControls.entries()) {
      for (const action of control.actions) {
        const button = deps.document.createElement("button");
        button.type = "button";
        button.className = "quiet-button";
        button.dataset["adaptiveWorkflowId"] = control.workflowId;
        button.dataset["workflowAction"] = action;
        deps.bindText(button, () => deps.translate(ADAPTIVE_ACTION_KEYS[action], { number: index + 1 }));
        button.onclick = () => deps.controlWorkflow(snapshot.projectId, control.workflowId, action);
        actions.append(button);
      }
    }
  };
}
