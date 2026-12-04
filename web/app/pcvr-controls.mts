import { onLocaleChange, t } from './i18n.mjs';

interface PcvrStatus {
  installed: boolean;
  running: boolean;
}

interface TauriApiWindow extends Window {
  __TAURI__?: {
    tauri?: {
      invoke<T>(command: string, args?: Record<string, unknown>): Promise<T>;
    };
  };
}

export function setupPcvrControls(document: Document, window: TauriApiWindow): void {
  const section = document.getElementById('pcvr-controls');
  const status = document.getElementById('pcvr-status');
  const launch = document.getElementById('pcvr-launch');
  const invoke = window.__TAURI__?.tauri?.invoke;
  if (!section || !status || !(launch instanceof HTMLButtonElement) || !invoke) return;

  section.hidden = false;
  let current: PcvrStatus | undefined;
  const render = (): void => {
    status.textContent = !current
      ? t('pcvr.checking')
      : !current.installed
        ? t('pcvr.missing')
        : current.running
          ? t('pcvr.running')
          : t('pcvr.stopped');
    launch.disabled = !current?.installed || current.running;
    launch.textContent = current?.running ? t('pcvr.running') : t('pcvr.launch');
  };
  const refresh = async (): Promise<void> => {
    try {
      current = await invoke<PcvrStatus>('pcvr_status');
      render();
    } catch (error: unknown) {
      status.textContent = t('pcvr.failed', { p1: error instanceof Error ? error.message : String(error) });
      launch.disabled = true;
    }
  };

  launch.addEventListener('click', () => {
    launch.disabled = true;
    status.textContent = t('pcvr.checking');
    const projectId = document.getElementById('project-list') instanceof HTMLSelectElement
      ? (document.getElementById('project-list') as HTMLSelectElement).value
      : '';
    const editor = document.getElementById('editor-panel');
    const assetId = editor?.dataset['pcvrAssetId'] ?? '';
    const revision = Number(editor?.dataset['pcvrRevision']);
    const handoff = projectId && assetId && Number.isSafeInteger(revision) && revision >= 0
      ? { projectId, assetId, revision }
      : {};
    void invoke<PcvrStatus>('launch_pcvr', handoff).then((result) => {
      current = result;
      render();
    }).catch((error: unknown) => {
      status.textContent = t('pcvr.failed', { p1: error instanceof Error ? error.message : String(error) });
      launch.disabled = false;
    });
  });
  onLocaleChange(render);
  render();
  void refresh();
  window.setInterval(() => {
    if (current?.running) void refresh();
  }, 2_000);
}
