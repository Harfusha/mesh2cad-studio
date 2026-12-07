import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { test } from 'node:test';

const repositoryRoot = resolve(dirname(fileURLToPath(import.meta.url)), '..');

test('tracked source uses TypeScript instead of authored JavaScript', () => {
  const files = execFileSync('git', ['ls-files', '--', '*.js', '*.mjs', '*.cjs'], {
    cwd: repositoryRoot,
    encoding: 'utf8',
  }).trim();

  assert.equal(files, '', `Authored JavaScript remains tracked:\n${files}`);
});
