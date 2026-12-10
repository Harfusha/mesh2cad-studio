import { onLocaleChange, t } from './i18n.mjs';

interface PcvrStatus {
  installed: boolean;
  running: boolean;
}

interface TauriApiWindow extends Window {
  __TAURI__?: {
    tauri?: {
      invoke(command: string, args?: Record<string, unknown>): Promise<unknown>;
    };
  };
}

function parsePcvrStatus(value: unknown): PcvrStatus {
  if (typeof value !== 'object' || value === null || Array.isArray(value)) {
    throw new TypeError('Invalid PCVR status response');
  }
  const record = value as Record<string, unknown>;
  const installed = record['installed'];
  const running = record['running'];
  if (typeof installed !== 'boolean' || typeof running !== 'boolean') {
    throw new TypeError('Invalid PCVR status response');
  }
  return { installed, running };
}

export function setupPcvrControls(
  document: Document,
  window: TauriApiWindow,
  currentCandidateId: () => string | undefined = () => undefined,
): void {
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
      current = parsePcvrStatus(await invoke('pcvr_status'));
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
    const candidateId = currentCandidateId();
    const selection = candidateId && /^cad-[0-9a-f]{24}$/.test(candidateId)
      ? { candidateId }
      : assetId ? { assetId } : null;
    const handoff = projectId && selection && Number.isSafeInteger(revision) && revision >= 0
      ? { projectId, revision, ...selection }
      : {};
    void invoke('launch_pcvr', handoff).then((result) => {
      current = parsePcvrStatus(result);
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
