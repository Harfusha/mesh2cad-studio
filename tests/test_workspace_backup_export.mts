import assert from 'node:assert/strict';
import test from 'node:test';
import { createWorkspaceBackupExporter, type WorkspaceBackupDependencies } from '../web/app/workspace-backup-export.mts';

class ButtonMock { disabled = false; checked = true; href = ''; download = ''; clicks = 0; click(): void { this.clicks++; } }

function fixture(overrides: Partial<WorkspaceBackupDependencies> = {}) {
  const calls: unknown[][] = [];
  const button = new ButtonMock();
  const confirmBox = new ButtonMock();
  const link = new ButtonMock();
  const deps: WorkspaceBackupDependencies = {
    confirmed: () => confirmBox.checked,
    confirmBox: () => confirmBox as unknown as HTMLInputElement,
    button: () => button as unknown as HTMLButtonElement,
    fetch: async (url, init) => { calls.push(['fetch', url, init]); return new Response(new Blob(['archive']), { status: 200 }); },
    createObjectURL: blob => { calls.push(['create-url', blob.size]); return 'blob:backup'; },
    revokeObjectURL: url => calls.push(['revoke', url]),
    createDownloadLink: () => link as unknown as HTMLAnchorElement,
    setTimeout: (callback, delay) => { calls.push(['timeout', delay, callback]); return callback; },
    translate: key => key,
    report: render => calls.push(['report', render()]),
    ...overrides,
  };
  return { calls, button, confirmBox, link, exportBackup: createWorkspaceBackupExporter(deps) };
}

test('requires explicit unencrypted backup acknowledgement', async () => {
  const subject = fixture({ confirmed: () => false });
  await assert.rejects(subject.exportBackup(), /explicitly.confirm/);
  assert.equal(subject.calls.length, 0);
  assert.equal(subject.button.disabled, false);
});

test('downloads the archive, clears acknowledgement and revokes its object URL later', async () => {
  const subject = fixture();
  await subject.exportBackup();
  assert.equal(subject.button.disabled, false);
  assert.equal(subject.confirmBox.checked, false);
  assert.equal(subject.link.href, 'blob:backup');
  assert.equal(subject.link.download, 'scan2cad-workspace.s2cbak');
  assert.equal(subject.link.clicks, 1);
  const timeout = subject.calls.find(call => call[0] === 'timeout');
  assert.equal(timeout?.[1], 30_000);
  (timeout?.[2] as (() => void) | undefined)?.();
  assert.deepEqual(subject.calls.filter(call => call[0] === 'revoke'), [['revoke', 'blob:backup']]);
});

test('re-enables export when the server rejects the backup request', async () => {
  const subject = fixture({ fetch: async () => new Response('denied', { status: 409 }) });
  await assert.rejects(subject.exportBackup(), /409 denied/);
  assert.equal(subject.button.disabled, false);
  assert.equal(subject.confirmBox.checked, true);
});
