const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const vm = require('node:vm');

const app = readFileSync(join(__dirname, '..', 'web', 'app.js'), 'utf8');
const library = import('../web/app/project-library.mjs');
function production(start, end) {
  const first = app.indexOf(start), last = app.indexOf(end, first);
  assert.ok(first > 0 && last > first);
  return app.slice(first, last);
}
function deferred() {
  let resolve, reject;
  const promise = new Promise((accept, fail) => { resolve = accept; reject = fail; });
  return { promise, resolve, reject };
}
function fixture() {
  const requests = [], applied = [], feedback = [], navigations = [], refreshes = [];
  const nodes = new Map();
  const node = id => {
    if (!nodes.has(id)) nodes.set(id, {
      value: id === 'projects-overview-name' ? 'Bracket' : '',
      setAttribute() {}, removeAttribute() {}, focus() {},
    });
    return nodes.get(id);
  };
  const context = {
    state: { project: { id: 'old', name: 'Existing part', revision: 9 }, projects: [],
      asset: { asset_id: 'scan-old' }, candidate: { candidate_id: 'model-old' } },
    projectOpenGeneration: 0, projectCreatePending: false, pendingProjectId: '',
    savedItemsStatus: () => 'Current project saved work',
    projectsRefreshGeneration: 0, projectsRefreshPending: false,
    $: node,
    document: { body: { dataset: { studioView: 'projects' } } },
    t: key => key, projectErrorMessage: error => error.message,
    setProjectFeedback: (...args) => feedback.push(args),
    setCreateFeedback: (...args) => feedback.push(args),
    bindText: (target, render) => { target.text = render(); },
    syncProjectActions() {}, report() {},
    enterProjectWorkspace: () => navigations.push(context.state.project.id),
    readProjectSnapshot: (_read, id) => { const request = deferred(); requests.push({ id, ...request }); return request.promise; },
    api: (path, method, body) => { const request = deferred(); requests.push({ path, method, body, ...request }); return request.promise; },
    applyProjectSnapshot: snapshot => { applied.push(snapshot); context.state.project = snapshot.project; },
    renderProjectChoices: projects => { context.state.projects = projects; },
    renderProjectsOverview() {},
    refreshProjectLibrary: options => { refreshes.push(options); return new Promise(() => {}); },
  };
  vm.runInNewContext(production('async function openProject(', "if($('wizard-project-select'))"), context);
  vm.runInNewContext(production('async function createProject(', "$('create').onclick"), context);
  return { context, requests, applied, feedback, navigations, refreshes, node };
}

test('project opening reads all prerequisites before producing a complete snapshot', async () => {
  const { readProjectSnapshot } = await library;
  const calls = [], pending = [];
  const result = readProjectSnapshot(path => {
    calls.push(path); const next = deferred(); pending.push(next); return next.promise;
  }, 'project-a');
  assert.equal(calls.length, 6);
  assert.ok(calls.every(path => path.startsWith('/projects/project-a')));
  let settled = false; result.then(() => { settled = true; });
  pending[0].resolve({ id: 'project-a' }); pending[1].resolve([]); pending[2].resolve([]);
  pending[3].resolve({ photos: [] }); pending[4].resolve([]);
  await Promise.resolve(); assert.equal(settled, false);
  pending[5].resolve([]);
  const snapshot = await result;
  assert.equal(snapshot.project.id, 'project-a');
  assert.equal(snapshot.job, null);
});

test('a resumable build must also be readable before a project snapshot is ready', async () => {
  const { readProjectSnapshot } = await library;
  const calls = [], job = deferred();
  const reconstruction = { id: 'job-a', type: 'SMART_GPU_RECONSTRUCTION', status: 'PAUSED', updated_at: '2026-11-29T10:00:00Z' };
  const result = readProjectSnapshot(path => {
    calls.push(path);
    if (path.endsWith('/workflows')) return Promise.resolve([reconstruction]);
    if (path.includes('/reconstruction-jobs/')) return job.promise;
    return Promise.resolve(path.endsWith('/project-a') ? { id: 'project-a' } : []);
  }, 'project-a');
  await Promise.resolve(); await Promise.resolve();
  job.resolve({ id: 'job-a', status: 'PAUSED' });
  const snapshot = await result;
  assert.equal(calls.at(-1), '/projects/project-a/smart-gpu/reconstruction-jobs/job-a');
  assert.equal(snapshot.job.status, 'PAUSED');
  assert.equal(snapshot.reconstruction, reconstruction);
});

test('project search matches Czech names without accents and preserves user content', async () => {
  const { filterProjects } = await library;
  const projects = [{ id: 'a', name: 'Příruba motoru' }, { id: 'b', name: 'Workshop Bracket' }];
  assert.deepEqual(filterProjects(projects, 'MOTORU priruba'), [projects[0]]);
  assert.deepEqual(filterProjects(projects, 'BRACKET'), [projects[1]]);
  assert.deepEqual(filterProjects(projects, 'absent'), []);
  assert.deepEqual(filterProjects(projects, '  '), projects);
  assert.equal(projects[0].name, 'Příruba motoru');
});

test('project search keeps the same results with a Turkish browser locale', async t => {
  const { filterProjects } = await library;
  const localeLowerCase = String.prototype.toLocaleLowerCase;
  t.mock.method(String.prototype, 'toLocaleLowerCase', function () {
    return localeLowerCase.call(this, 'tr');
  });
  const project = { id: 'c', name: 'İpek fixture' };
  assert.deepEqual(filterProjects([project], 'ipek'), [project]);
});

test('a failed project read keeps the old session and exposes a retry', async () => {
  const f = fixture(), original = f.context.state.project, originalModel = f.context.state.candidate;
  const operation = f.context.openProject('broken', { enterWorkspace: true });
  assert.equal(f.context.state.project, original);
  assert.equal(f.context.pendingProjectId, 'broken');
  f.requests[0].reject(new Error('Cannot read saved scans'));
  assert.equal(await operation, false);
  assert.equal(f.applied.length, 0);
  assert.equal(f.context.state.project, original);
  assert.equal(f.context.state.candidate, originalModel);
  assert.equal(f.node('wizard-project-select').value, 'old');
  assert.equal(f.feedback.at(-1)[1], 'error');
  assert.equal(typeof f.feedback.at(-1)[2], 'function');
  assert.deepEqual(f.navigations, []);
  assert.equal(f.context.pendingProjectId, '');
});

test('the newest project selection wins even when the previous response arrives last', async () => {
  const f = fixture();
  const first = f.context.openProject('a', { enterWorkspace: true });
  const second = f.context.openProject('b', { enterWorkspace: true });
  f.requests[1].resolve({ project: { id: 'b' } });
  assert.equal(await second, true);
  f.requests[0].resolve({ project: { id: 'a' } });
  assert.equal(await first, false);
  assert.equal(f.applied.length, 1);
  assert.equal(f.context.state.project.id, 'b');
  assert.deepEqual(f.navigations, ['b']);
});

test('a superseded project failure cannot report an error over a newer success', async () => {
  const f = fixture();
  const first = f.context.openProject('a');
  const second = f.context.openProject('b');
  f.requests[1].resolve({ project: { id: 'b' } }); await second;
  const before = f.feedback.length;
  f.requests[0].reject(new Error('Stale failure')); await first;
  assert.equal(f.feedback.length, before);
  assert.equal(f.context.state.project.id, 'b');
});

test('returning to the current project preserves its session and cancels an older pending open', async () => {
  const f = fixture(), original = f.context.state.project;
  const pending = f.context.openProject('other');
  assert.equal(await f.context.openProject('old', { enterWorkspace: true }), true);
  f.requests[0].resolve({ project: { id: 'other' } }); await pending;
  assert.equal(f.requests.length, 1);
  assert.equal(f.context.state.project, original);
  assert.equal(f.context.state.candidate.candidate_id, 'model-old');
  assert.equal(f.applied.length, 0);
  assert.deepEqual(f.navigations, ['old']);
  assert.equal(f.node('wizard-saved-status').text, 'Current project saved work');
});

test('pending project creation sends one POST despite repeated submission', async () => {
  const f = fixture();
  const first = f.context.createProject('Bracket', { enterWorkspace: true });
  assert.equal(await f.context.createProject('Bracket', { enterWorkspace: true }), null);
  assert.equal(f.requests.length, 1);
  assert.equal(f.requests[0].method, 'POST');
  assert.equal(f.context.projectCreatePending, true);
  f.requests[0].resolve({ id: 'created', name: 'Bracket', revision: 0 });
  assert.equal((await first).id, 'created');
  assert.equal(f.context.projectCreatePending, false);
  assert.equal(f.applied.length, 1);
  assert.equal(f.node('projects-overview-name').value, '');
  assert.deepEqual(f.navigations, ['created']);
  assert.equal(f.refreshes[0].created, true);
});

test('creation failure preserves the name and current model and allows a fresh attempt', async () => {
  const f = fixture(), original = f.context.state.project;
  const first = f.context.createProject('Bracket');
  f.requests[0].reject(new Error('Storage unavailable'));
  assert.equal(await first, null);
  assert.equal(f.node('projects-overview-name').value, 'Bracket');
  assert.equal(f.context.state.project, original);
  assert.equal(f.context.state.candidate.candidate_id, 'model-old');
  assert.equal(f.context.projectCreatePending, false);
  const retry = f.context.createProject('Bracket');
  assert.equal(f.requests.length, 2);
  f.requests[1].resolve({ id: 'new', name: 'Bracket', revision: 0 }); await retry;
  assert.equal(f.applied.length, 1);
});

test('a saved project is not presented as unsaved if its workspace cannot open', async () => {
  const f = fixture();
  f.context.applyProjectSnapshot = () => { throw new Error('Could not render the workspace'); };
  const creation = f.context.createProject('Bracket');
  f.requests[0].resolve({ id: 'saved', name: 'Bracket', revision: 0 });
  await creation;
  assert.equal(f.requests.length, 1);
  assert.equal(f.context.state.projects[0].id, 'saved');
  assert.equal(f.node('projects-overview-name').value, '');
  const [message, kind, retry] = f.feedback.at(-1);
  assert.match(message(), /home.savedOpenFailed/);
  assert.equal(kind, 'error');
  assert.equal(typeof retry, 'function');
  const reopening = retry();
  assert.equal(f.requests.at(-1).id, 'saved');
  f.context.applyProjectSnapshot = snapshot => { f.context.state.project = snapshot.project; };
  f.requests.at(-1).resolve({ project: { id: 'saved' } }); await reopening;
  assert.equal(f.context.state.project.id, 'saved');
});

test('the resume panel is empty and hidden before the first project exists', () => {
  const f = fixture();
  f.context.state.project = null; f.context.savedResumeSnapshot = null;
  const actions = f.node('wizard-resume-actions'); let clears = 0;
  actions.replaceChildren = () => { clears++; };
  vm.runInNewContext(production('function renderProjectResume(', 'function renderSavedItems('), f.context);
  f.context.renderProjectResume();
  assert.equal(f.node('wizard-resume').hidden, true);
  assert.equal(clears, 1);
});

test('a creation response cannot take over a newer explicit project selection', async () => {
  const f = fixture();
  const creation = f.context.createProject('Bracket', { enterWorkspace: true });
  const opening = f.context.openProject('chosen', { enterWorkspace: true });
  f.requests[1].resolve({ project: { id: 'chosen' } }); await opening;
  f.requests[0].resolve({ id: 'created', name: 'Bracket', revision: 0 }); await creation;
  assert.equal(f.context.state.project.id, 'chosen');
  assert.deepEqual(f.navigations, ['chosen']);
  assert.ok(f.context.state.projects.some(project => project.id === 'created'));
});

test('an older project-list response cannot replace a newer list', async () => {
  const f = fixture();
  vm.runInNewContext(production('async function refreshProjects(', 'async function refreshProjectLibrary('), f.context);
  const first = f.context.refreshProjects(), second = f.context.refreshProjects();
  f.requests[1].resolve([{ id: 'new' }]); await second;
  f.requests[0].resolve([{ id: 'old' }]); await first;
  assert.equal(f.context.state.projects[0].id, 'new');
  assert.equal(f.context.projectsRefreshPending, false);
});

test('a project-list refresh retains a selection changed while the request was pending', async () => {
  const f = fixture();
  for (const id of ['project-list', 'wizard-project-select']) {
    const menu = f.node(id); menu.value = 'a'; menu.options = [];
    menu.add = option => menu.options.push(option);
    menu.replaceChildren = (...options) => { menu.options = options; menu.value = ''; };
  }
  f.context.translatedOption = (render, value) => ({ value, text: render() });
  f.context.projectChoiceName = project => project.id;
  f.context.projectChoiceLabel = project => project.id;
  vm.runInNewContext(production('function renderProjectChoices(', 'async function refreshProjects('), f.context);
  vm.runInNewContext(production('async function refreshProjects(', 'async function refreshProjectLibrary('), f.context);
  const pending = f.context.refreshProjects();
  f.node('wizard-project-select').value = 'b';
  f.requests[0].resolve([{ id: 'a' }, { id: 'b' }]); await pending;
  assert.equal(f.node('wizard-project-select').value, 'b');
  assert.equal(f.node('project-list').value, 'a');
});

function scanFixture() {
  const f = fixture();
  Object.assign(f.context, {
    projectSelectionGeneration: 1, savedProjectGeneration: 1, candidateSelectionGeneration: 1,
    run: action => action(), resetCandidatePreview() {}, invalidateCleaningReview() {}, clearCleaningExclusions() {},
    renderAssets() {}, selectAsset: asset => { f.context.state.asset = asset; f.applied.push(asset); },
    setWizardStep: step => { f.context.step = step; },
    refreshReferencePhotos: async () => [], loadAssetPreview: async id => ({ asset_id: id }),
  });
  vm.runInNewContext(production('async function openSavedScan(', "$('asset-list').onchange"), f.context);
  return f;
}

test('a saved scan opens by its ID even after Add another scan clears the advanced selector', async () => {
  const f = scanFixture();
  assert.equal(f.node('asset-list').value, '');
  const loading = f.context.openSavedScan('saved-scan');
  f.requests[0].resolve([{ asset_id: 'saved-scan', original_name: 'Part.ply', calibrated: true }]);
  await loading;
  assert.equal(f.context.state.asset.asset_id, 'saved-scan');
  assert.equal(f.node('asset-list').value, 'saved-scan');
  assert.equal(f.context.step, 2);
});

test('a delayed saved-scan response cannot replace the most recently chosen scan', async () => {
  const f = scanFixture();
  const first = f.context.openSavedScan('scan-a'), second = f.context.openSavedScan('scan-b');
  const assets = [{ asset_id: 'scan-a' }, { asset_id: 'scan-b' }];
  f.requests[1].resolve(assets); await second;
  f.requests[0].resolve(assets); await first;
  assert.equal(f.context.state.asset.asset_id, 'scan-b');
  assert.equal(f.applied.length, 1);
});
