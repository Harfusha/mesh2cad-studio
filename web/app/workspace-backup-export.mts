export interface WorkspaceBackupDependencies {
  confirmed(): boolean;
  confirmBox(): HTMLInputElement;
  button(): HTMLButtonElement;
  fetch(url: string, init: RequestInit): Promise<Response>;
  createObjectURL(blob: Blob): string;
  revokeObjectURL(url: string): void;
  createDownloadLink(): HTMLAnchorElement;
  setTimeout(callback: () => void, delay: number): unknown;
  translate(key: string): string;
  report(message: () => string): void;
}

export function createWorkspaceBackupExporter(deps: WorkspaceBackupDependencies) {
  return async function exportWorkspaceBackup(): Promise<void> {
    if (!deps.confirmed()) throw new Error(deps.translate('app.module.explicitly.confirm.that.the.export.is.not.encrypted'));
    const button = deps.button();
    button.disabled = true;
    try {
      const response = await deps.fetch('/api/v1/workspace/backup', {
        method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ acknowledge_unencrypted: true }),
      });
      if (!response.ok) throw new Error(`${deps.translate('app.module.export.rejected.http')}${response.status} ${await response.text()}`);
      const url = deps.createObjectURL(await response.blob());
      const link = deps.createDownloadLink();
      link.href = url;
      link.download = 'scan2cad-workspace.s2cbak';
      link.click();
      deps.setTimeout(() => deps.revokeObjectURL(url), 30_000);
      deps.confirmBox().checked = false;
      deps.report(() => deps.translate('app.module.backup.downloaded.an.unencrypted.archive.of.all.projects'));
    } finally {
      button.disabled = false;
    }
  };
}
