const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const vm = require('node:vm');

const app = readFileSync(join(__dirname, '..', 'web', 'app.js'), 'utf8');
const start = app.indexOf('async function refreshCurrentSavedItems(');
const end = app.indexOf("const savedProjects=$('wizard-saved-projects');", start);
assert.ok(start > 0 && end > start);
const production = app.slice(start, end);

function deferred() {
  let resolve;
  const promise = new Promise(accept => { resolve = accept; });
  return { promise, resolve };
}

function fixture() {
  const renders = [], requests = [], pending = [];
  const menu = { value: '', options: [{ value: 'project-a' }], add(option) { this.options.push(option); } };
  const context = {
    state: { project: { id: 'project-a', revision: 4 }, asset: { asset_id: 'scan-a' }, candidate: { candidate_id: 'model-a' } },
    savedItemsRefreshGeneration: 0, savedProjectGeneration: 3, projectSelectionGeneration: 2,
    api: (path, ...args) => {
      requests.push([path, args]);
      const next = deferred(); pending.push(next); return next.promise;
    },
    $: id => { assert.equal(id, 'wizard-project-select'); return menu; },
    revision: () => context.state.project.revision,
    translatedOption: (render, value) => ({ value, text: render() }),
    projectChoiceName: project => project.id,
    renderSavedItems: (...args) => renders.push(args),
  };
  vm.runInNewContext(production, context, { filename: 'app-saved-items.js' });
  const resolve = offset => {
    pending.slice(offset, offset + 4).forEach((request, i) => request.resolve([{ kind: i, batch: offset }]));
  };
  return { context, renders, requests, pending, resolve, menu };
}

test('opening saved items reads current lists without resetting project, geometry or selection generations', async () => {
  const f = fixture();
  const before = JSON.stringify(f.context.state);
  const request = f.context.refreshCurrentSavedItems();
  assert.equal(f.requests.length, 4);
  assert.ok(f.requests.every(([path, args]) => path.startsWith('/projects/project-a/') && args.length === 0));
  f.resolve(0); await request;
  assert.equal(f.renders.length, 1);
  assert.equal(f.renders[0][4], 'project-a');
  assert.equal(f.menu.value, 'project-a');
  assert.equal(JSON.stringify(f.context.state), before);
  assert.equal(f.context.savedProjectGeneration, 3);
  assert.equal(f.context.projectSelectionGeneration, 2);
});

for (const change of ['project', 'selection', 'revision']) {
  test(`a saved-items response is discarded after the ${change} changes`, async () => {
    const f = fixture();
    const request = f.context.refreshCurrentSavedItems();
    if (change === 'project') f.context.state.project = { id: 'project-b', revision: 4 };
    if (change === 'selection') f.context.savedProjectGeneration++;
    if (change === 'revision') f.context.state.project.revision++;
    f.resolve(0); await request;
    assert.equal(f.renders.length, 0);
    assert.equal(f.menu.value, '');
  });
}

test('a slower previous sidebar refresh cannot replace a newer list', async () => {
  const f = fixture();
  const first = f.context.refreshCurrentSavedItems();
  const second = f.context.refreshCurrentSavedItems();
  f.resolve(4); await second;
  f.resolve(0); await first;
  assert.equal(f.renders.length, 1);
  assert.equal(f.renders[0][0][0].batch, 4);
});
