import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import {
  clearStudioCheckbox,
  createStudioElementAccessor,
  readStudioControlValue,
  studioCheckboxControl,
  studioCheckboxChecked,
  studioDisabledControl,
  studioElementIdsByTag,
  studioValueControl,
} from '../web/app/studio-element-accessor.mts';

const html = readFileSync(new URL('../web/index.html', import.meta.url), 'utf8');

test('all typed app element ids match their declared HTML tag', () => {
  for (const tag of Object.keys(studioElementIdsByTag) as (keyof typeof studioElementIdsByTag)[]) {
    for (const id of studioElementIdsByTag[tag]) {
      assert.match(html, new RegExp(`<${tag}\\b[^>]*\\bid=["']${id}["']`, 'i'), `${tag}#${id}`);
    }
  }
});

test('fails fast for a missing required element and keeps dynamic ids nullable', () => {
  const input = { id: 'backup-confirm' } as HTMLInputElement;
  const accessor = createStudioElementAccessor({
    getElementById: (id: string) => id === 'backup-confirm' ? input : null,
  } as unknown as Document);
  assert.equal(accessor('backup-confirm'), input);
  assert.throws(() => accessor('asset-list'), /Required Studio element not found/);
  assert.equal(accessor('clean-backend-details'), null);
});

test('reads value controls and clears only checkbox inputs', () => {
  const text = { tagName: 'INPUT', value: '12.5' } as unknown as HTMLInputElement;
  const select = { tagName: 'SELECT', value: 'family-a' } as unknown as HTMLSelectElement;
  const checkbox = { tagName: 'INPUT', type: 'checkbox', checked: true } as unknown as HTMLInputElement;
  const textElement = { tagName: 'DIV', value: 'ignored' } as unknown as HTMLElement;

  assert.equal(readStudioControlValue(text), '12.5');
  assert.equal(readStudioControlValue(select), 'family-a');
  assert.equal(readStudioControlValue(null), '');
  assert.equal(readStudioControlValue(textElement), '');
  assert.equal(studioCheckboxChecked(checkbox), true);
  clearStudioCheckbox(checkbox);
  assert.equal(checkbox.checked, false);
  clearStudioCheckbox(select as unknown as HTMLElement);
  assert.equal(studioCheckboxChecked(select as unknown as HTMLElement), false);
});

test('narrows nullable value, checkbox, and disabled controls from their runtime shape', () => {
  const text = { tagName: 'INPUT', value: '12.5' } as unknown as HTMLElement;
  const textarea = { tagName: 'TEXTAREA', value: 'notes' } as unknown as HTMLElement;
  const checkbox = { tagName: 'INPUT', type: 'checkbox', checked: false } as unknown as HTMLElement;
  const button = { tagName: 'BUTTON', disabled: true } as unknown as HTMLElement;
  const wrong = { tagName: 'DIV', value: 'ignored', disabled: 'yes' } as unknown as HTMLElement;

  assert.equal(studioValueControl(text), text);
  assert.equal(studioValueControl(textarea), textarea);
  assert.equal(studioValueControl(button), null);
  assert.equal(studioCheckboxControl(checkbox), checkbox);
  assert.equal(studioCheckboxControl(text), null);
  assert.equal(studioDisabledControl(button), button);
  assert.equal(studioDisabledControl(wrong), null);
});
