export interface WorkflowFeedbackDependencies {
  element: (id: string) => HTMLElement | null;
  getLocale: () => string;
  bindText: (target: Element, render: () => string) => void;
}

export function createWorkflowFeedbackController(deps: WorkflowFeedbackDependencies) {
  let message: (() => string) | null = null;
  let kind = 'info';
  let shown = false;

  function render(): void {
    if (!message) return;
    const text = message();
    const log = deps.element('log');
    if (log) deps.bindText(log, () => `${text}\n${new Date().toLocaleTimeString(deps.getLocale())}`);
    const feedback = deps.element('workflow-feedback');
    if (!feedback) return;
    deps.bindText(feedback, () => text);
    feedback.hidden = !shown || !text || (kind === 'info' && text === deps.element('workflow-stage-help')?.textContent);
    feedback.dataset['kind'] = kind;
    feedback.setAttribute('role', kind === 'error' ? 'alert' : 'status');
  }

  function report(value: unknown, severity = 'info'): void {
    message = typeof value === 'function'
      ? () => String((value as () => unknown)() ?? '')
      : () => String(value ?? '');
    kind = severity;
    shown = true;
    render();
  }

  function clear(): void {
    message = () => '';
    render();
  }

  function dismiss(): void {
    shown = false;
  }

  return { report, render, clear, dismiss };
}
