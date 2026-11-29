const assert = require('node:assert/strict');
const path = require('node:path');
const { existsSync, readFileSync } = require('node:fs');
const { pathToFileURL } = require('node:url');
const test = require('node:test');
const layout = () => import(pathToFileURL(path.resolve('web/app/layout.mjs')).href);

function element(dataset = {}) {
  return {
    hidden: false, dataset, children: [], attributes: {}, listeners: {},
    addEventListener(type, listener) { this.listeners[type] = listener; },
    setAttribute(name, value) { this.attributes[name] = value; },
    getAttribute(name) { return this.attributes[name] ?? null; },
    removeAttribute(name) { delete this.attributes[name]; },
    append(child) { this.children.push(child); },
    prepend(child) { this.children.unshift(child); },
    querySelector() { return null; },
    querySelectorAll() { return []; },
  };
}

function navigationFixture() {
  const links = ['projects', 'workspace', 'settings'].map(view => element({ view }));
  const nav = element();
  nav.querySelectorAll = () => links;
  const overview = element();
  const editor = element({ active: 'false', hasProject: 'false' });
  const settings = element();
  const elements = { 'studio-primary-nav': nav, 'projects-overview': overview, 'editor-panel': editor, 'settings-view': settings };
  const events = [];
  const window = { location: { hash: '' }, listeners: {}, Event: class { constructor(type) { this.type = type; } },
    addEventListener(type, callback) { this.listeners[type] = callback; }, dispatchEvent(event) { events.push(event.type); } };
  const document = { body: element(), documentElement: element(), getElementById: id => elements[id] || null };
  for (const id of ['projects-overview-title', 'workspace-title', 'settings-title']) {
    elements[id] = { focus() { document.activeElement = elements[id]; } };
  }
  const click = view => nav.listeners.click({ target: { closest: () => links.find(link => link.dataset.view === view) } });
  return { document, window, overview, editor, settings, links, click, events };
}

test('Studio entry imports only existing local modules', () => {
  const entry = path.resolve('web/app.js');
  const source = readFileSync(entry, 'utf8');
  const imports = [...source.matchAll(/from\s+['"](\.[^'"]+)['"]/g)];
  assert.ok(imports.length > 0);
  for (const [, specifier] of imports) assert.ok(existsSync(path.resolve(path.dirname(entry), specifier)), `${specifier} is missing`);
});

test('navigation shows exactly one view and a project is required to enter the workspace', async () => {
  const { setupStudioNavigation } = await layout();
  const fixture = navigationFixture();
  const { document, window, overview, editor, settings, links, click } = fixture;
  setupStudioNavigation(document, window);
  assert.deepEqual([overview.hidden, editor.hidden, settings.hidden], [false, true, true]);
  click('workspace');
  assert.deepEqual([overview.hidden, editor.hidden, settings.hidden], [false, true, true]);
  editor.dataset.hasProject = 'true';
  click('workspace');
  assert.deepEqual([overview.hidden, editor.hidden, settings.hidden], [true, false, true]);
  assert.equal(document.activeElement, document.getElementById('workspace-title'), 'keyboard navigation should land at the opened view heading');
  assert.equal(editor.dataset.active, 'true');
  assert.equal(links[1].getAttribute('aria-current'), 'page');
  click('settings');
  assert.deepEqual([overview.hidden, editor.hidden, settings.hidden], [true, true, false]);
  assert.equal(editor.dataset.active, 'false');
  assert.equal(links[1].getAttribute('aria-current'), null);
  assert.equal(links[2].getAttribute('aria-current'), 'page');
  assert.equal(document.activeElement, document.getElementById('settings-title'));
  assert.equal(editor.dataset.hasProject, 'true', 'view changes must retain the project');
  click('workspace');
  assert.equal(editor.hidden, false);
});

test('hash navigation restores a useful view without revealing unrelated forms', async () => {
  const { setupStudioNavigation } = await layout();
  const fixture = navigationFixture();
  fixture.editor.dataset.hasProject = 'true';
  fixture.window.location.hash = '#studio-settings-panel';
  setupStudioNavigation(fixture.document, fixture.window);
  assert.equal(fixture.settings.hidden, false);
  assert.equal(fixture.editor.hidden, true);
  fixture.window.location.hash = '#pipeline-wizard';
  fixture.window.listeners.hashchange();
  assert.equal(fixture.settings.hidden, true);
  assert.equal(fixture.editor.hidden, false);
  fixture.window.location.hash = '#projects-overview';
  fixture.window.listeners.hashchange();
  assert.equal(fixture.overview.hidden, false);
  assert.ok(fixture.events.includes('scan2cad:projects-view'));
});

test('context tools follow the active stage while preserving their inputs and child availability', async () => {
  const { setWorkspaceStage } = await layout();
  const scan = element({ workflowStages: '1 2' });
  const prepare = element({ workflowStages: '2' });
  const review = element({ workflowStages: '4' });
  const approval = element(); approval.hidden = true;
  review.children.push(approval);
  prepare.inputValue = '8.2';
  prepare.open = true;
  const workspace = element();
  const inspector = element(); inspector.scrollTop = 240;
  const tools = element(); tools.querySelectorAll = () => [scan, prepare, review];
  const document = { getElementById: id => ({ 'editor-workspace': workspace, 'editor-inspector': inspector, 'advanced-tools-section': tools })[id] || null,
    querySelectorAll: () => [scan, prepare, review] };
  setWorkspaceStage(document, 2);
  assert.deepEqual([scan.hidden, prepare.hidden, review.hidden], [false, false, true]);
  assert.equal(tools.hidden, false);
  assert.equal(inspector.scrollTop, 0, 'a different task starts at its heading');
  inspector.scrollTop = 180;
  setWorkspaceStage(document, 2);
  assert.equal(inspector.scrollTop, 180, 'refreshing the same task keeps the current tool in view');
  setWorkspaceStage(document, 4);
  assert.deepEqual([scan.hidden, prepare.hidden, review.hidden], [true, true, false]);
  assert.equal(approval.hidden, true, 'stage navigation must not bypass a runtime approval gate');
  assert.equal(prepare.inputValue, '8.2');
  assert.equal(prepare.open, true);
  assert.equal(inspector.scrollTop, 0, 'scroll from a long advanced tool must not hide the new task');
  setWorkspaceStage(document, 3);
  assert.equal(tools.hidden, true, 'an empty tool disclosure should not be shown');
  setWorkspaceStage(document, 99);
  assert.equal(workspace.dataset.workflowStage, '3');
});

test('source panel can collapse and reopen without destroying its state', async () => {
  const { setupEditorWorkspace } = await layout();
  const sidebar = element(); sidebar.hidden = true;
  const tree = element(); tree.children = [{ selected: 'scan-123', value: 'Measured bracket' }];
  const inspector = element();
  const workspace = element({ sourcesCollapsed: 'true' });
  const toggle = element(); toggle.setAttribute('aria-expanded', 'false');
  const left = element(); left.hidden = true;
  const elements = { 'editor-sidebar': sidebar, 'editor-source-tree-content': tree, 'editor-inspector-content': inspector,
    'editor-workspace': workspace, 'workspace-sources-toggle': toggle, 'editor-left-resizer': left };
  const document = { getElementById: id => elements[id] || null, querySelector: () => null, querySelectorAll: () => [] };
  setupEditorWorkspace(document);
  toggle.listeners.click();
  assert.equal(sidebar.hidden, false);
  assert.equal(left.hidden, false);
  assert.equal(workspace.dataset.sourcesCollapsed, 'false');
  toggle.listeners.click();
  assert.equal(sidebar.hidden, true);
  assert.equal(toggle.getAttribute('aria-expanded'), 'false');
  assert.deepEqual(tree.children, [{ selected: 'scan-123', value: 'Measured bracket' }]);
});

test('diagnostics stay a deliberate disclosure rather than opening on desktop resize', async () => {
  const { setupDiagnosticsDrawer } = await layout();
  const drawer = element(); drawer.open = true;
  setupDiagnosticsDrawer({ getElementById: () => drawer });
  assert.equal(drawer.open, false);
});

test('workflow navigation, language and primary action hooks remain uniquely addressable', () => {
  const html = readFileSync(path.resolve('web/index.html'), 'utf8');
  for (const id of ['studio-language', 'studio-tool-search', 'workspace-title', 'workflow-stage-nav', 'workflow-feedback', 'workflow-next-action', 'wizard-prepare-btn',
    'wizard-build-intro', 'wizard-build-progress', 'wizard-run-btn', 'wizard-reconstruction-retry', 'viewer-empty-state']) {
    assert.equal([...html.matchAll(new RegExp(`id="${id}"`, 'g'))].length, 1, `${id} must be unique`);
  }
  const nav = html.slice(html.indexOf('<nav id="workflow-stage-nav"'), html.indexOf('</nav>', html.indexOf('<nav id="workflow-stage-nav"')));
  for (const stage of [1, 2, 3, 4]) assert.match(nav, new RegExp(`<button[^>]+id="step-node-${stage}"`));
  assert.ok(html.indexOf('<nav id="workflow-stage-nav"') < html.indexOf('id="editor-workspace"'), 'step navigation belongs outside the narrow inspector');
  assert.match(html, /<html lang="en">/);
  assert.ok(!html.includes('id="studio-mode-toggle"'), 'no global expert mode');
});
