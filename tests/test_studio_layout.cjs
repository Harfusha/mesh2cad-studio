const assert = require('node:assert/strict');
const path = require('node:path');
const { existsSync, readFileSync } = require('node:fs');
const { pathToFileURL } = require('node:url');
const test = require('node:test');

test('Studio entry imports only existing local modules', () => {
  const entry = path.resolve('web/app.js');
  const source = readFileSync(entry, 'utf8');
  const imports = [...source.matchAll(/from\s+['"](\.[^'"]+)['"]/g)];
  assert.ok(imports.length > 0, 'expected local Studio imports');
  for (const [, specifier] of imports) {
    assert.ok(existsSync(path.resolve(path.dirname(entry), specifier)), `${specifier} is missing`);
  }
});

test('editor layout moves the existing panels into their stable work areas', async () => {
  const { setupEditorWorkspace } = await import(
    pathToFileURL(path.resolve('web/app/layout.mjs')).href
  );
  const makeElement = () => ({
    children: [],
    append(child) { this.children.push(child); },
    closest() { return { name: 'section' }; },
  });
  const elements = new Map([
    ['editor-sidebar', makeElement()],
    ['editor-inspector', makeElement()],
    ['projects-panel', makeElement()],
    ['analysis-family', makeElement()],
    ['params', makeElement()],
  ]);
  const history = makeElement();
  const document = {
    getElementById(id) { return elements.get(id) ?? null; },
    querySelector(selector) {
      return selector === '.candidate-history-section' ? history : null;
    },
  };

  setupEditorWorkspace(document);

  assert.deepEqual(elements.get('editor-sidebar').children, [
    elements.get('projects-panel'), history,
  ]);
  assert.deepEqual(elements.get('editor-inspector').children, [
    { name: 'section' }, { name: 'section' },
  ]);
});

