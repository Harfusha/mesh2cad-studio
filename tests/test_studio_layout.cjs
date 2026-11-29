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
    ['editor-source-tree-content', makeElement()],
    ['editor-inspector', makeElement()],
    ['editor-inspector-content', makeElement()],
    ['pipeline-wizard', makeElement()],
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

  assert.deepEqual(elements.get('editor-source-tree-content').children, [
    elements.get('projects-panel'), history,
  ]);
  assert.deepEqual(elements.get('editor-inspector-content').children, [
    elements.get('pipeline-wizard'), { name: 'section' }, { name: 'section' },
  ]);
});

test('source and version tree is collapsible and the model canvas gets the center column', () => {
  const html = readFileSync(path.resolve('web/index.html'), 'utf8');
  const css = readFileSync(path.resolve('web/studio.css'), 'utf8');
  assert.match(html, /<details id="editor-source-tree" class="editor-source-tree" open>/);
  assert.match(html, /id="editor-source-tree-content"/);
  assert.match(css, /grid-template-columns:minmax\(210px,var\(--editor-left-width,240px\)\) 8px minmax\(0,1fr\) 8px minmax\(260px,var\(--editor-right-width,300px\)\)/);
  assert.match(css, /\.scan-viewport-wrap\{height:clamp\(500px,70vh,850px\)\}/);
  assert.match(html, /id="editor-left-resizer"[^>]+role="separator"/);
  assert.match(html, /id="editor-right-resizer"[^>]+role="separator"/);
});

test('project overview opens one workspace containing the workflow and editor', async () => {
  const { setupStudioNavigation } = await import(
    pathToFileURL(path.resolve('web/app/layout.mjs')).href
  );
  const listeners = {};
  const elements = new Map();
  const makeView = (dataset = {}) => ({ hidden: false, dataset, closest() { return null; } });
  const nav = { addEventListener(type, listener) { listeners[type] = listener; } };
  const workflow = makeView();
  const overview = makeView();
  const editor = makeView({ active: 'false', hasProject: 'false' });
  elements.set('projects-overview', overview);
  elements.set('studio-primary-nav', nav);
  elements.set('pipeline-wizard', workflow);
  elements.set('editor-panel', editor);
  elements.set('wizard-saved-projects', makeView());
  const document = { getElementById(id) { return elements.get(id) ?? null; } };
  const window = { location: { hash: '' }, addEventListener() {} };

  setupStudioNavigation(document, window);
  assert.equal(overview.hidden, false);
  assert.equal(workflow.hidden, false);
  listeners.click({ target: { closest: () => ({ hash: '#editor-panel' }) } });
  assert.equal(overview.hidden, false);
  assert.equal(editor.hidden, true);

  editor.dataset.hasProject = 'true';
  listeners.click({ target: { closest: () => ({ hash: '#editor-panel' }) } });
  assert.equal(editor.hidden, false);
  assert.equal(workflow.hidden, false);
  listeners.click({ target: { closest: () => ({ hash: '#wizard-saved-projects' }) } });
  assert.equal(workflow.hidden, false);
  assert.equal(editor.hidden, false);
  listeners.click({ target: { closest: () => ({ hash: '#projects-overview' }) } });
  assert.equal(overview.hidden, false);
  assert.equal(editor.hidden, true);
});

test('Auto-Tune names the selected candidate and opens the existing review flow', () => {
  const html = readFileSync(path.resolve('web/index.html'), 'utf8');
  const source = readFileSync(path.resolve('web/app.js'), 'utf8');
  assert.match(html, /id="cad-autotune"[^>]+hidden[^>]+title="Návrh pouze pro vybranou desku/);
  assert.match(source, /\$\('cad-autotune'\)\.hidden=doc\.cad_ir\?\.family!=='PLATE_FOUR_HOLES'/);
  assert.match(source, /\$\('cad-autotune'\)\.hidden=true/);
  assert.match(source, /cad\/autotune`,'POST',\{candidate_id:candidateId,expected_revision:expectedRevision\}/);
  assert.match(source, /showCopilotChangePreview\(preview,`Auto-Tune:/);
  assert.match(source, /Návrh Auto-Tune čeká na kontrolu a výslovné potvrzení/);
});

