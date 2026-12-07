interface EditorCopyDependencies {
  editor(): HTMLInputElement | HTMLTextAreaElement | null;
  button(): HTMLElement | null;
  writeText(text: string): Promise<void>;
  bindText(element: Element | null, render: () => string): void;
  translate(key: string, values?: Record<string, string | number>): string;
  report(render: () => string): void;
  errorMessage(error: unknown): string;
  schedule(callback: () => void, delayMs: number): void;
}

export function createEditorCopyAction(deps: EditorCopyDependencies) {
  return async function copyEditorScript(): Promise<void> {
    const text = deps.editor()?.value;
    if (!text) return;
    try {
      await deps.writeText(text);
      const button = deps.button();
      const label = button?.querySelector('[data-i18n]') ?? button;
      deps.bindText(label, () => deps.translate('app.updateProExportHub.copied'));
      deps.schedule(() => {
        deps.bindText(label, () => deps.translate('ui.hub-copy-editor-script.copy'));
      }, 2000);
      deps.report(() => deps.translate('app.module.python.file.copied.to.the.clipboard'));
    } catch (error: unknown) {
      deps.report(() => deps.translate('app.updateProExportHub.copy.failed', { p1: deps.errorMessage(error) }));
    }
  };
}
