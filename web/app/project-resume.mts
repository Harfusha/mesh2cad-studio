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
interface AdaptiveWorkflowControl { workflowId: string; sourceName?: string; status: string; actions: AdaptiveWorkflowAction[] }
interface ProjectResumeDependencies {
  document: Document;
  panel(): HTMLElement | null;
  actions(): HTMLElement | null;
  savedSnapshot(): unknown;
  setSavedSnapshot(snapshot: unknown): void;
  currentProjectId(): string | undefined;
  hasWorkspaceContent(): boolean;
  controlWorkflow(projectId: string, workflowId: string, action: AdaptiveWorkflowAction): Promise<void>;
  reportWorkflowError(error: unknown): void;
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
  pause: "home.adaptiveWorkflowPauseAction",
  resume: "home.adaptiveWorkflowResumeAction",
  cancel: "home.adaptiveWorkflowCancelAction",
};

const ADAPTIVE_STATUS_KEYS: Readonly<Record<string, string>> = {
  RUNNING: "home.adaptiveWorkflowStatusRunning",
  QUEUED: "home.adaptiveWorkflowStatusQueued",
  PAUSE_REQUESTED: "home.adaptiveWorkflowStatusPausing",
  PAUSED: "home.adaptiveWorkflowStatusPaused",
  INTERRUPTED: "home.adaptiveWorkflowStatusInterrupted",
  WAITING_FOR_INPUT: "home.adaptiveWorkflowStatusWaiting",
  REVIEW_REQUIRED: "home.adaptiveWorkflowStatusReview",
};

function adaptiveWorkflowControls(workflows: readonly unknown[], assets: readonly unknown[]): AdaptiveWorkflowControl[] {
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
    const parameters = typeof payload?.["parameters"] === "object" && payload["parameters"] !== null
      && !Array.isArray(payload["parameters"]) ? payload["parameters"] as Record<string, unknown> : null;
    const sourceAssetId = [workflow["asset_id"], payload?.["primary_asset_id"], payload?.["source_asset_id"], parameters?.["asset_id"]]
      .find((value): value is string => typeof value === "string" && value.length > 0);
    const source = assets.find(value => typeof value === "object" && value !== null && !Array.isArray(value)
      && (value as Record<string, unknown>)["asset_id"] === sourceAssetId) as Record<string, unknown> | undefined;
    const sourceName = typeof source?.["original_name"] === "string" ? source["original_name"]
      : sourceAssetId ? `Scan ${sourceAssetId.slice(-8)}` : undefined;
    const status = typeof workflow["status"] === "string" ? workflow["status"] : "UNKNOWN";
    let actions: AdaptiveWorkflowAction[];
    switch (status) {
      case "RUNNING": actions = ["pause", "cancel"]; break;
      case "QUEUED":
      case "PAUSE_REQUESTED":
      case "PAUSED":
      case "INTERRUPTED":
      case "WAITING_FOR_INPUT":
      case "REVIEW_REQUIRED": actions = ["cancel"]; break;
      default: actions = [];
    }
    if (status === "PAUSED" || status === "INTERRUPTED")
      actions.unshift("resume");
    if (actions.length > 0) controls.push({ workflowId, status, actions, ...(sourceName === undefined ? {} : { sourceName }) });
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
  const pending = new Map<string, AdaptiveWorkflowAction>();
  const pendingKey = (projectId: string, workflowId: string) => `${projectId}\u0000${workflowId}`;
  const focusWorkflowControl = (actions: HTMLElement, workflowId: string, action?: string): void => {
    const controls = Array.from(actions.querySelectorAll<HTMLElement>(
      "[data-adaptive-workflow-id], [data-adaptive-workflow-identity]",
    ));
    const button = controls.find(control => control.dataset["adaptiveWorkflowId"] === workflowId
      && control.dataset["workflowAction"] === action && !(control as HTMLButtonElement).disabled);
    const identity = controls.find(control => control.dataset["adaptiveWorkflowIdentity"] === workflowId);
    (button ?? identity)?.focus({ preventScroll: true });
  };
  const renderProjectResume = (value: unknown = deps.savedSnapshot()): void => {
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
    const adaptiveControls = adaptiveWorkflowControls(snapshot.workflows, snapshot.assets);
    panel.hidden = deps.hasWorkspaceContent() && adaptiveControls.length === 0;
    const groups: ResumeGroup[] = [
      { key: "home.resumeQuestions", count: snapshot.questions.filter(question => question.status === "PENDING").length, target: "wizard-saved-questions" },
      { key: "home.resumeAlignments", count: deps.pendingAlignments(snapshot.workflows), target: "wizard-multiscan-select" },
      { key: "home.resumeEdits", count: deps.pendingEdits(snapshot.workflows), target: "wizard-cleaning-select" },
      { key: "home.resumeModels", count: snapshot.candidates.length, target: "wizard-model-select" },
      { key: "home.resumeScans", count: snapshot.assets.length, target: "wizard-scan-select" },
    ].filter(group => group.count > 0);
    panel.hidden ||= groups.length === 0 && adaptiveControls.length === 0;
    const signature = JSON.stringify([snapshot.projectId, groups, adaptiveControls, [...pending.entries()]]);
    if (actions.dataset["signature"] === signature) return;
    const focused = deps.document.activeElement as HTMLElement | null;
    const focusedWorkflowId = focused?.dataset["adaptiveWorkflowId"] ?? focused?.dataset["adaptiveWorkflowIdentity"];
    const focusedAction = focused?.dataset["workflowAction"];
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
    for (const control of adaptiveControls) {
      const key = pendingKey(snapshot.projectId, control.workflowId);
      const isPending = pending.has(key);
      const identityValues = () => ({
        workflow: deps.translate("home.adaptiveWorkflowName"),
        scan: control.sourceName ?? deps.translate("home.adaptiveWorkflowNoScan"),
        status: deps.translate(ADAPTIVE_STATUS_KEYS[control.status] ?? "home.adaptiveWorkflowStatusUnknown"),
        id: control.workflowId.slice(-8),
      });
      const group = deps.document.createElement("div");
      group.className = "adaptive-workflow-control";
      group.dataset["adaptiveWorkflowId"] = control.workflowId;
      group.setAttribute("role", "group");
      group.setAttribute("aria-labelledby", `adaptive-workflow-${encodeURIComponent(control.workflowId)}`);
      group.setAttribute("title", control.workflowId);
      if (isPending) group.setAttribute("aria-busy", "true");
      const label = deps.document.createElement("span");
      label.className = "adaptive-workflow-identity";
      label.id = `adaptive-workflow-${encodeURIComponent(control.workflowId)}`;
      label.dataset["adaptiveWorkflowIdentity"] = control.workflowId;
      label.tabIndex = -1;
      deps.bindText(label, () => deps.translate("home.adaptiveWorkflowIdentity", identityValues()));
      group.append(label);
      for (const action of control.actions) {
        const button = deps.document.createElement("button");
        button.type = "button";
        button.className = "quiet-button";
        button.disabled = isPending;
        button.dataset["adaptiveWorkflowId"] = control.workflowId;
        button.dataset["workflowAction"] = action;
        if (isPending) button.setAttribute("aria-busy", "true");
        deps.bindText(button, () => isPending
          ? deps.translate("home.adaptiveWorkflowActionPending", { action: deps.translate(ADAPTIVE_ACTION_KEYS[action]) })
          : deps.translate(ADAPTIVE_ACTION_KEYS[action]));
        button.onclick = () => {
          if (pending.has(key)) return;
          const restoreFocus = deps.document.activeElement === button;
          pending.set(key, action);
          renderProjectResume(snapshot);
          if (restoreFocus) focusWorkflowControl(actions, control.workflowId, action);
          void (async () => {
            try {
              await deps.controlWorkflow(snapshot.projectId, control.workflowId, action);
            } catch (error: unknown) {
              if (deps.currentProjectId() === snapshot.projectId) deps.reportWorkflowError(error);
            } finally {
              pending.delete(key);
              renderProjectResume(deps.savedSnapshot());
              if (restoreFocus) focusWorkflowControl(actions, control.workflowId, action);
            }
          })();
        };
        group.append(button);
      }
      actions.append(group);
    }
    if (focusedWorkflowId) focusWorkflowControl(actions, focusedWorkflowId, focusedAction);
  };
  return renderProjectResume;
}
