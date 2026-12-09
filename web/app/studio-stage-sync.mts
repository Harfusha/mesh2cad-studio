const stages = ["scan", "clean", "cad", "inspect_export"] as const;

export interface StudioStageSyncDependencies {
  projectId(): string | null | undefined;
  currentStep(): number;
  setStep(step: number): void;
  isActive(): boolean;
  request(path: string, method: "GET" | "POST", body?: unknown): Promise<unknown>;
  onError(error: unknown): void;
}

export function studioStepFromStage(value: unknown): number | null {
  if (typeof value !== "object" || value === null) return null;
  const record = value as Record<string, unknown>;
  const index = record["stage_index"];
  if (typeof index !== "number" || !Number.isInteger(index) || index < 0 || index >= stages.length) return null;
  return record["stage"] === stages[index] ? index + 1 : null;
}

function isRejectedStageWrite(error: unknown): boolean {
  if (typeof error !== "object" || error === null || !("status" in error)) return false;
  const { status } = error;
  return typeof status === "number" && status >= 400 && status < 500 && status !== 408 && status !== 429;
}

export function createStudioStageSynchronizer(dependencies: StudioStageSyncDependencies) {
  let observedProjectId: string | null = null;
  let observedStep: number | null = null;
  let version = 0;
  let pendingWrites = 0;
  let pendingStage: { projectId: string; step: number } | null = null;
  let hydratingProject = false;
  let applyingRemoteStage = false;
  let requestInFlight = false;
  let lastErrorProjectId: string | null = null;
  let timer: ReturnType<typeof setInterval> | null = null;
  let writeQueue = Promise.resolve();

  const route = (projectId: string): string => `/projects/${encodeURIComponent(projectId)}/studio/stage`;

  const observeProject = (projectId: string | null): void => {
    if (projectId === observedProjectId) return;
    observedProjectId = projectId;
    observedStep = null;
    pendingStage = null;
    lastErrorProjectId = null;
    version += 1;
  };

  const reportError = (projectId: string, error: unknown): void => {
    if (lastErrorProjectId === projectId) return;
    lastErrorProjectId = projectId;
    dependencies.onError(error);
  };

  const enqueueWrite = (projectId: string, step: number): Promise<void> => {
    pendingStage = { projectId, step };
    pendingWrites += 1;
    writeQueue = writeQueue.then(async () => {
      const stage = pendingStage;
      const isCurrentStage = (): boolean =>
        pendingStage === stage && dependencies.projectId() === projectId;
      try {
        if (!stage || stage.projectId !== projectId || !isCurrentStage()) return;
        await dependencies.request(route(projectId), "POST", {
          stage: stages[stage.step - 1],
          stage_index: stage.step - 1,
          source: "desktop",
        });
        if (isCurrentStage()) {
          pendingStage = null;
          lastErrorProjectId = null;
        }
      } catch (error: unknown) {
        if (isCurrentStage()) {
          if (isRejectedStageWrite(error)) {
            pendingStage = null;
            observedStep = null;
          }
          if (dependencies.isActive()) reportError(projectId, error);
        }
      } finally {
        pendingWrites -= 1;
      }
    });
    return writeQueue;
  };

  const poll = async (): Promise<void> => {
    const projectId = dependencies.projectId() || null;
    observeProject(projectId);
    if (!projectId || !dependencies.isActive() || requestInFlight || pendingWrites > 0) return;

    const retryStage = pendingStage;
    if (retryStage?.projectId === projectId) {
      requestInFlight = true;
      try {
        await enqueueWrite(projectId, retryStage.step);
      } finally {
        requestInFlight = false;
      }
      return;
    }

    requestInFlight = true;
    const requestVersion = version;
    const isCurrentPoll = (): boolean =>
      projectId === dependencies.projectId() && requestVersion === version &&
      dependencies.isActive() && pendingWrites === 0;
    try {
      const response = await dependencies.request(route(projectId), "GET");
      if (!isCurrentPoll()) return;
      if (typeof response !== "object" || response === null ||
        !("project_id" in response) || response.project_id !== projectId) return;
      if ("source" in response && response.source === "initial") return;
      const step = studioStepFromStage(response);
      if (step === null) return;
      observedStep = step;
      lastErrorProjectId = null;
      if (step !== dependencies.currentStep()) {
        applyingRemoteStage = true;
        try {
          dependencies.setStep(step);
        } finally {
          applyingRemoteStage = false;
        }
      }
    } catch (error: unknown) {
      if (isCurrentPoll()) reportError(projectId, error);
    } finally {
      requestInFlight = false;
    }
  };

  const localStepChanged = (step: number): Promise<void> => {
    const projectId = dependencies.projectId() || null;
    observeProject(projectId);
    if (hydratingProject || applyingRemoteStage || !projectId || !Number.isInteger(step) || step < 1 || step > stages.length) {
      return Promise.resolve();
    }
    if (observedStep === step && pendingStage === null) return Promise.resolve();
    observedStep = step;
    version += 1;
    return enqueueWrite(projectId, step);
  };

  const hydrateProject = (applySnapshot: () => void): void => {
    hydratingProject = true;
    try {
      applySnapshot();
    } finally {
      hydratingProject = false;
    }
  };

  const start = (): void => {
    if (timer !== null) return;
    void poll();
    timer = globalThis.setInterval(() => { void poll(); }, 2_000);
  };

  return { hydrateProject, localStepChanged, poll, start };
}
