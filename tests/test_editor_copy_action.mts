import assert from 'node:assert/strict';
import test from 'node:test';
import { createEditorCopyAction } from '../web/dist/app/editor-copy-action.mjs';

function fixture() {
  const editor = { value: 'cadquery script' } as HTMLTextAreaElement;
  const button = { querySelector: () => label } as unknown as HTMLElement;
  const label = {} as Element;
  const writes: string[] = [];
  const messages: string[] = [];
  const labels: string[] = [];
  const scheduled: Array<() => void> = [];
  let writeError: unknown;
  const action = createEditorCopyAction({
    editor: () => editor,
    button: () => button,
    writeText: async text => { if (writeError) throw writeError; writes.push(text); },
    bindText: (element, render) => { if (element === label) labels.push(render()); },
    translate: (key, values) => `${key}${values ? `:${JSON.stringify(values)}` : ''}`,
    report: render => messages.push(render()),
    errorMessage: error => error instanceof Error ? error.message : String(error),
    schedule: callback => { scheduled.push(callback); },
  });
  return {
    action, editor, writes, messages, labels, scheduled,
    failWith(error: unknown) { writeError = error; },
  };
}

test('editor copy writes script and restores localized button label after delay', async () => {
  const state = fixture();
  await state.action();
  assert.deepEqual(state.writes, ['cadquery script']);
  assert.deepEqual(state.labels, ['app.updateProExportHub.copied']);
  assert.match(state.messages[0] ?? '', /copied.to.the.clipboard/);
  assert.equal(state.scheduled.length, 1);
  state.scheduled[0]?.();
  assert.deepEqual(state.labels, ['app.updateProExportHub.copied', 'ui.hub-copy-editor-script.copy']);
});

test('editor copy skips empty content and reports clipboard errors', async () => {
  const state = fixture();
  state.editor.value = '';
  await state.action();
  assert.deepEqual(state.writes, []);
  assert.deepEqual(state.messages, []);

  state.editor.value = 'script';
  state.failWith(new Error('clipboard denied'));
  await state.action();
  assert.match(state.messages[0] ?? '', /copy.failed.*clipboard denied/);
  assert.deepEqual(state.labels, []);
});
