type FeedbackMessage = string | (() => string);

interface ProjectFeedbackDependencies {
  projectFeedback(): HTMLElement | null;
  retryButton(): HTMLButtonElement | null;
  createFeedback(): HTMLElement | null;
  bindText(target: Element, render: () => string): void;
}

export function createProjectFeedbackController(deps: ProjectFeedbackDependencies) {
  let generation = 0;

  function setProjectFeedback(message: FeedbackMessage | null = null, kind = "info", retry: (() => unknown) | null = null): number {
    const currentGeneration = ++generation;
    const feedback = deps.projectFeedback();
    if (feedback) {
      deps.bindText(feedback, typeof message === "function" ? message : () => message ?? "");
      feedback.hidden = !message;
      feedback.dataset["kind"] = kind;
      feedback.setAttribute("role", kind === "error" ? "alert" : "status");
    }
    const button = deps.retryButton();
    if (button) {
      button.hidden = !retry;
      button.onclick = retry ? () => { void retry(); } : null;
    }
    return currentGeneration;
  }

  function setCreateFeedback(message: FeedbackMessage | null = null, kind = "info"): void {
    const feedback = deps.createFeedback();
    if (!feedback) return;
    deps.bindText(feedback, typeof message === "function" ? message : () => message ?? "");
    feedback.hidden = !message;
    feedback.dataset["kind"] = kind;
    feedback.setAttribute("role", kind === "error" ? "alert" : "status");
  }

  return {
    setProjectFeedback,
    setCreateFeedback,
    isCurrentGeneration: (value: number): boolean => value === generation,
  };
}
