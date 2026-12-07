import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { createStudioElementAccessor, studioElementIdsByTag } from '../web/app/studio-element-accessor.mts';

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
