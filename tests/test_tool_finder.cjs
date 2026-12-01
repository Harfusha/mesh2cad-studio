const { test } = require('node:test');
const assert = require('node:assert/strict');
const catalog = import('../web/app/tool-catalog.mjs');
const workflow = import('../web/app/workflow.mjs');
const copy = import('../web/app/locales/tool-search.mjs');

async function context(state = {}, stage = 1, extra = {}) {
  const { deriveWorkflow } = await workflow;
  return { workflow: deriveWorkflow(state), stage, derived: state.asset?.source_kind === 'DERIVED_CAD', hasPhotos: false, ...extra };
}
const project = { id: 'project-a' };
const scan = { asset_id: 'scan-a', calibrated: false };
const model = { candidate_id: 'model-a' };
const tool = async id => (await catalog).TOOL_CATALOG.find(item => item.id === id);

test('all capability groups have translated navigation destinations in both languages', async () => {
  const { TOOL_CATALOG } = await catalog;
  const { messages } = await copy;
  assert.equal(new Set(TOOL_CATALOG.map(item => item.id)).size, TOOL_CATALOG.length);
  for (const group of ['project', 'prepare', 'build', 'review', 'settings']) {
    assert.ok(TOOL_CATALOG.some(item => item.group === group));
  }
  for (const item of TOOL_CATALOG) {
    for (const locale of ['en', 'cs']) {
      assert.ok(messages[locale][item.key], `${locale}: ${item.key}`);
      assert.ok(messages[locale][`toolSearch.group.${item.group}`]);
    }
    assert.ok(item.target);
    assert.equal(typeof item.action, 'undefined', 'Search destinations must not execute application operations');
  }
});

test('search finds English and Czech tasks regardless of the displayed language or accents', async () => {
  const { searchTools } = await catalog;
  const { messages } = await copy;
  const ctx = await context({ project, asset: scan });
  for (const [query, id] of [['měřítko', 'units'], ['meritko', 'units'], ['scale', 'units'], ['podstavec', 'cleaning'], ['lasso', 'cleaning'], ['json', 'definition'], ['zaloha', 'backup'], ['dxf', 'exportTools']]) {
    for (const locale of ['en', 'cs']) {
      const other = locale === 'en' ? 'cs' : 'en';
      const found = searchTools(query, ctx, key => messages[locale][key] || key, key => messages[other][key] || key);
      assert.ok(found.some(item => item.tool.id === id), `${locale}: ${query} → ${id}`);
    }
  }
  assert.deepEqual(searchTools('nonexistent xyztool', ctx, key => messages.en[key] || key), []);
});

test('missing data explains unavailable tools without gating independent settings', async () => {
  const { toolUnavailableReason } = await catalog;
  const empty = await context();
  assert.equal(toolUnavailableReason(await tool('units'), empty), 'toolSearch.needProject');
  assert.equal(toolUnavailableReason(await tool('backup'), empty), '');
  assert.equal(toolUnavailableReason(await tool('terminal'), empty), '');
  const created = await context({ project });
  assert.equal(toolUnavailableReason(await tool('units'), created), 'toolSearch.needScan');
  assert.equal(toolUnavailableReason(await tool('build'), created), 'toolSearch.needScan');
  assert.equal(toolUnavailableReason(await tool('editModel'), created), 'toolSearch.needModel');
  assert.equal(toolUnavailableReason(await tool('photoAnnotations'), created), 'toolSearch.needPhoto');
  assert.equal(toolUnavailableReason(await tool('definition'), created), '');
  assert.equal(toolUnavailableReason(await tool('constraints'), created), '');
});

test('stage choice respects readiness and keeps contextual tools in the current valid stage', async () => {
  const { toolUnavailableReason, toolStage } = await catalog;
  const selected = await context({ project, asset: scan }, 2);
  assert.equal(toolUnavailableReason(await tool('build'), selected), 'workflow.needScale');
  assert.equal(toolStage(await tool('build'), selected), null);
  assert.equal(toolStage(await tool('units'), selected), 2);
  assert.equal(toolStage(await tool('constraints'), selected), 1);
  const reviewing = await context({ project, asset: { ...scan, calibrated: true }, candidate: model }, 4);
  assert.equal(toolStage(await tool('constraints'), reviewing), 4);
  assert.equal(toolStage(await tool('frame'), reviewing), 4);
  assert.equal(toolStage(await tool('units'), reviewing), 2);
});

test('saved scans open the source library without leaving the current stage', async () => {
  const { toolStage } = await catalog;
  const savedScans = await tool('savedScans');
  const reviewing = await context({ project, asset: { ...scan, calibrated: true }, candidate: model }, 4);
  assert.equal(toolStage(savedScans, reviewing), null);
  assert.equal(savedScans.sidebar, true);
  assert.equal(savedScans.target, '#wizard-saved-projects > summary');
});

test('measurement search explains an unavailable preview while keeping layers reachable', async () => {
  const { toolUnavailableReason } = await catalog;
  const loadingPreview = await context({ project, asset: scan }, 2, { canMeasurePreview: false });
  assert.equal(toolUnavailableReason(await tool('measure'), loadingPreview), 'toolSearch.needVisiblePreview');
  assert.equal(toolUnavailableReason(await tool('layers'), loadingPreview), '');
});

test('derived models retain supported editing while original-source tools remain restricted', async () => {
  const { toolUnavailableReason } = await catalog;
  const derived = await context({ project, asset: { ...scan, source_kind: 'DERIVED_CAD', calibrated: true }, candidate: model }, 4);
  for (const id of ['units', 'alignment', 'shape', 'frame']) {
    assert.equal(toolUnavailableReason(await tool(id), derived), 'toolSearch.needOriginal');
  }
  assert.equal(toolUnavailableReason(await tool('cleaning'), derived), '', 'Manual cuts on derived models remain supported; individual modes own their restrictions');
  assert.equal(toolUnavailableReason(await tool('export'), derived), '');
});

test('running and interrupted work remains reachable without implying a new build is allowed', async () => {
  const { toolStage, toolUnavailableReason } = await catalog;
  for (const status of ['RUNNING', 'PAUSED', 'INTERRUPTED', 'CANCEL_REQUESTED']) {
    const ctx = await context({ project, asset: { ...scan, calibrated: true }, reconstructionJob: { status } }, 2);
    assert.equal(ctx.workflow.canBuild, false);
    assert.equal(toolUnavailableReason(await tool('build'), ctx), '');
    assert.equal(toolStage(await tool('build'), ctx), 3);
  }
});
