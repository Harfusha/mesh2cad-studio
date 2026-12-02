const assert = require('node:assert/strict');
const test = require('node:test');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const vm = require('node:vm');

const studio = readFileSync(join(__dirname, '..', 'web', 'index.html'), 'utf8');
const app = readFileSync(join(__dirname, '..', 'web', 'app.js'), 'utf8');
const messages = require('../web/app/locales/messages.js');
const i18n = require('../web/app/i18n-core.js');

// Copy checks follow explicit catalog keys so both shipped languages retain the
// same safety information. Application behavior is checked independently below.
function localizedCopy(key, source = app) {
  assert.ok(source.includes(key), `The UI must use ${key}`);
  assert.equal(typeof messages.en[key], 'string');
  assert.equal(typeof messages.cs[key], 'string');
  return messages.cs[key];
}

test('cleaning coordinate labels distinguish confirmed millimeters from raw scan units', () => {
  const units = require('../web/cleaning-units.js');
  i18n.setLocale('en');
  assert.equal(units.coordinateUnitLabel('MM'), 'mm');
  assert.equal(units.coordinateUnitLabel('SOURCE_UNITS'), 'scan units');
  i18n.setLocale('cs');
  assert.equal(units.coordinateUnitLabel('SOURCE_UNITS'), 'jednotky skenu');
  assert.equal(units.coordinateUnitLabel(null), 'jednotky skenu');
});

test('symmetry review labels coordinates from calibration and proposal metadata', () => {
  assert.match(studio, /id="clean-coordinate-space"/);
  assert.match(studio, /data-clean-unit/);
  assert.match(app, /applyCleaningCoordinateSpace\(state\.asset\?\.calibrated\?'MM':'SOURCE_UNITS'\)/);
  assert.match(app, /result\.coordinate_space\|\|'SOURCE_UNITS'/);
  assert.match(localizedCopy('app.applyCleaningCoordinateSpace.scale.is.not.confirmed.coordinates.use.scan.units'), /nejde o rozměry v mm/);
});

test('reference photo copy does not claim image analysis', () => {
  assert.match(localizedCopy('ui.p.photos.are.saved.as.visual.references.for', studio), /Neurčují měřítko ani nemění tvar modelu/);
});

test('unsupported mass and manufacturing metrics stay out of the export panel', () => {
  assert.doesNotMatch(studio, /metric-dfm-badge|metric-overhangs|metric-mass/);
  assert.doesNotMatch(studio, /hub-export-gcode|CNC & 3D G-kód/);
  assert.doesNotMatch(app, /hub-export-gcode|model\.gcode/);
  assert.doesNotMatch(app, /metric-dfm-badge|metric-overhangs|metric-mass/);
  assert.match(app, /validation\?\.status==='VALID'/);
  assert.match(app, /validation\?\.volume_mm3/);
  assert.doesNotMatch(app, /dx\*dy\*dz\*0\.45/);
});

test('export hub offers candidate-bound Auto-Tune only through explicit review', () => {
  assert.match(localizedCopy('ui.h3.export.and.measurement.overview', studio), /Soubory modelu a měření/);
  assert.match(localizedCopy('ui.hub-export-step.download.the.step.file.the.candidate.report', studio), /ověřte, zda jde o uzavřené těleso, nebo otevřený povrch/);
  assert.match(localizedCopy('ui.hub-gdt-report.open.available.geometric.measurements.this.is.not', studio), /nejde o certifikaci/);
  assert.doesNotMatch(studio, /hub-autotune-script|formální GD&T|přesný analytický model/);
  assert.doesNotMatch(app, /hub-autotune-script/);
  assert.match(studio, /id="cad-autotune"/);
  assert.match(app, /cad\/autotune`,'POST',\{candidate_id:candidateId,expected_revision:expectedRevision\}/);
  assert.match(app, /showCopilotChangePreview\(preview,t\("app.module.auto.tune.estimated.rms.mm.points.this.is"/);
  assert.match(app, /meshLoader=Boolean\(arts\['model\.mesh\.py'\]\)/);
  assert.match(app, /compileButton\.disabled=scriptBuildPending\|\|!pyArt\|\|meshLoader/);
  assert.match(localizedCopy('app.updateProExportHub.this.file.loads.a.triangle.mesh.it.is'), /nejde o parametrický CAD model/);
  assert.doesNotMatch(app, /FreeCAD \/ CadQuery Python skript byl zkopírován|Parametrický kód byl zkopírován/);
});

test('manual cut copy explains that thickened geometry does not identify a fixture', () => {
  assert.match(localizedCopy('ui.p.this.is.only.a.geometric.estimate.the', studio), /Aplikace nepozná, zda zesílený konec patří stojanu, nebo dílu/);
  assert.match(localizedCopy('ui.clean-cut-suggest.estimate.the.thick.end.boundary', studio), /Odhadnout hranici zesíleného konce/);
});

test('startup status tells a beginner what to do instead of exposing server capability', () => {
  assert.match(localizedCopy('app.checkMultiscanCapability.ready.choose.a.scan.or.project'), /Vyberte sken nebo projekt/);
  assert.ok(!app.includes("report('Server podporuje zarovnání více skenů.'"));
});

test('additional scans reuse a shared confirmed scale only after explicit user confirmation', async () => {
  assert.match(studio, /id=\"wizard-multiscan-scale-confirm\"/);
  assert.match(localizedCopy('ui.span.i.confirm.that.the.new.scans.use', studio), /Potvrzuji stejné měřítko pro nové skeny/);
  assert.match(localizedCopy('ui.p.shared.scale.is.used.only.when.all', studio), /všechny uložené skeny stejné potvrzené měřítko/);
  assert.match(localizedCopy('ui.p.shared.scale.is.used.only.when.all', studio), /Jinak měřítko nových skenů potvrďte zvlášť/);

  const multiscanReview = await import('../web/app/multiscan-review.mjs');
  const result = [
    multiscanReview.confirmedCommonScanScale([
      {asset_id:'scan-a', calibrated:true, source_kind:'SCAN', scale_mm_per_source_unit:1, scale_reference_id:'Creality Ferret'},
      {asset_id:'cad-a', calibrated:false, source_kind:'DERIVED_CAD'},
    ], ['scan-a'], 'scan-a'),
    multiscanReview.confirmedCommonScanScale([
      {asset_id:'scan-a', calibrated:true, source_kind:'SCAN', scale_mm_per_source_unit:1, scale_reference_id:'Ferret'},
      {asset_id:'scan-b', calibrated:false, source_kind:'SCAN'},
    ], ['scan-a','scan-b'], 'scan-a'),
    multiscanReview.confirmedCommonScanScale([
      {asset_id:'scan-a', calibrated:true, source_kind:'SCAN', scale_mm_per_source_unit:1, scale_reference_id:'Ferret'},
      {asset_id:'scan-b', calibrated:true, source_kind:'SCAN', scale_mm_per_source_unit:2, scale_reference_id:'Other'},
    ], ['scan-a','scan-b'], 'scan-a'),
  ];
  assert.deepEqual(result, [
    {scale_mm_per_source_unit:1, reference_id:'Creality Ferret', source_asset_id:'scan-a'}, null, null,
  ]);

  const uploadStart = app.indexOf('async function uploadMultipleScans');
  const uploadEnd = app.indexOf("if($('wizard-multiscan-confirm'))", uploadStart);
  const upload = app.slice(uploadStart, uploadEnd);
  assert.match(upload, /wizard-multiscan-scale-confirm/);
  assert.match(upload, /\/calibrate/);
  assert.match(upload, /USER_CONFIRMED_SAME_SCALE_AS/);

  const projectRoutes = readFileSync(join(__dirname, '..', 'scan2cad_recovery', 'routes', 'projects.py'), 'utf8');
  assert.match(projectRoutes, /["']scale_mm_per_source_unit["']:\s*float\(row\[["']scale["']\]\)/);
  assert.match(projectRoutes, /["']scale_reference_id["']:\s*row\[["']reference_id["']\]/);
});

test('cleaning plane inputs show useful precision without inventing missing values', () => {
  const line = app.split(/\r?\n/).find(item => item.startsWith('function cleaningInputValue('));
  assert.ok(line);
  const sandbox = {};
  vm.runInNewContext(`${line}; result=[cleaningInputValue(37.7956886), cleaningInputValue(-43.4401588), cleaningInputValue(0.7461326, 4), cleaningInputValue(null)]`, sandbox);
  assert.deepEqual(JSON.parse(JSON.stringify(sandbox.result)), ['37.796', '-43.440', '0.7461', '']);
});

test('resuming a workflow refreshes the selected project revision label', () => {
  const sourceStart = app.indexOf('function updateRevision(');
  const sourceEnd = app.indexOf('async function api(', sourceStart);
  assert.notEqual(sourceStart, -1);
  assert.notEqual(sourceEnd, -1);
  const project = { id: 'project-test', name: 'Testovací projekt', revision: 12 };
  const option = { textContent: 'Testovací projekt · rev 12' };
  const nodes = {
    project: { textContent: '' },
    'project-list': { value: 'project-test', selectedOptions: [option] },
  };
  vm.runInNewContext(`${app.slice(sourceStart, sourceEnd)}; updateRevision(13)`, {
    state: { project },
    $: id => nodes[id],
    projectChoiceLabel: value => `${value.name} · rev ${value.revision}`,
    t: key => messages.cs[key],
    bindText: (node, value) => { node.textContent = value(); },
  });
  assert.equal(project.revision, 13);
  assert.equal(nodes.project.textContent, 'Testovací projekt · revize 13');
  assert.equal(option.textContent, 'Testovací projekt · rev 13');
});

test('parametric shaft flange and elbow use the stored proposal IR build route', () => {
  for (const family of ['STEPPED_ROTARY_SHAFT', 'CIRCULAR_FLANGE_BOLT_CIRCLE', 'SWEPT_PIPE_ELBOW']) {
    assert.match(studio, new RegExp(`<option value="${family}"[^>]*>`));
  }
  assert.match(app, /cad\/build\/parametric-family/);
  assert.match(app, /usesStoredProposalIr\(state\.proposal\.family\)/);
});

test('upload and code compilation guard every awaited result with the captured selection', () => {
  assert.match(app, /const generation=\+\+savedProjectGeneration;\s*let projectGeneration=projectSelectionGeneration/);
  assert.match(app, /`\/projects\/\$\{projectId\}\/upload\?expected_revision=\$\{expectedRevision\}/);
  assert.match(app, /if\(!stillSelected\(\)\)return;\s*updateRevision\(assetDoc\.revision\)/);
  assert.match(app, /candidateSelectionGeneration===candidateGeneration/);
  assert.match(app, /state\.candidate\?\.candidate_id===recDoc\.candidate_id/);
});

test('scale step explains the scan based draft without promising automatic measurements', () => {
  const copy = localizedCopy('ui.p.use.the.units.selected.when.exporting.from', studio);
  assert.match(copy, /Použijte jednotky nastavené při exportu ze skeneru/);
  assert.match(copy, /označí nejistá nebo zakrytá místa/);
  assert.doesNotMatch(studio, /Tvar i rozměry změříme automaticky/);
});

test('main wizard explains that unclear shape as well as scale can require a question', async () => {
  const { messages: layout } = await import('../web/app/locales/layout.mjs');
  assert.match(layout.en['home.description'], /scans, model versions and exports/);
  assert.match(layout.cs['home.description'], /Skeny, verze modelu i exporty/);
  const help = localizedCopy('ui.p.use.the.units.selected.when.exporting.from', studio);
  assert.match(help, /tvar nebo měřítko jasné.*vyžádá měření, fotografii nebo další sken/);
  assert.match(messages.en['ui.p.use.the.units.selected.when.exporting.from'], /shape or scale is unclear.*ask for a measurement, photo or another scan/);
  assert.doesNotMatch(studio, /Zeptáme se jen na rozměry/);
});

test('symmetry gizmo builds an editable perpendicular cross and axis line', () => {
  const { buildAxisGizmoSegments } = require('../web/symmetry-gizmo.js');
  const origin = [2, 3, 4];
  const direction = [0, 0, 1];
  const cross = buildAxisGizmoSegments(origin, direction, 'cross', 5);
  assert.equal(cross.length, 2);
  for (const [start, end] of cross) {
    assert.ok(Math.abs(start[2] - origin[2]) < 1e-9);
    assert.ok(Math.abs(end[2] - origin[2]) < 1e-9);
    assert.ok(Math.abs(Math.hypot(...start.map((v, i) => v - origin[i])) - 5) < 1e-9);
    assert.ok(Math.abs(Math.hypot(...end.map((v, i) => v - origin[i])) - 5) < 1e-9);
  }
  const line = buildAxisGizmoSegments(origin, direction, 'line', 5);
  assert.equal(line.length, 1);
  assert.deepEqual(line[0], [[2, 3, -1], [2, 3, 9]]);
});

test('viewer overlays the proposed axis on the scan and exposes a drag handle', () => {
  const viewer = readFileSync(join(__dirname, '..', 'web', 'viewer.js'), 'utf8');
  assert.match(studio, /id="scan-axis-overlay"/);
  assert.match(studio, /data-axis-drag-handle/);
  assert.match(viewer, /setAxisGizmo/);
  assert.match(viewer, /axisGizmoMove\?\.\(\[\.\.\.axisGizmo\.origin\]\)/);
});

test('viewer does not present a missing scan as a valid zero point comparison', () => {
  const viewer = readFileSync(join(__dirname, '..', 'web', 'viewer.js'), 'utf8');
  assert.match(localizedCopy('viewer.setCadPreview.comparison.unavailable.no.scan.is.loaded', viewer), /Porovnání není k dispozici: sken není načten/);
  assert.match(localizedCopy('viewer.setCadPreview.comparison.unavailable.the.model.has.no.displayable.points', viewer), /Porovnání není k dispozici: model neobsahuje zobrazitelné body/);
});

// Source/model requests, response ordering and stale-selection protection run
// against the production functions in test_guided_selection.cjs.

test('candidate review shows planar fit deviation separately from mesh simplification', () => {
  const start = app.indexOf('function renderCandidate(doc)');
  const end = app.indexOf('function showDownloads', start);
  const render = app.slice(start, end);
  assert.match(render, /planar_patch_aggregation\?\.max_projection_mm/);
  assert.match(localizedCopy('app.renderCandidate.estimated.surface.fitting.deviation.mm.this.is.not', render), /Odhad odchylky proložení ploch/);
});

test('saved model keeps stored quality review after STEP integrity verification', () => {
  const start = app.indexOf("if($('wizard-open-model'))");
  const end = app.indexOf('function renderCandidate(doc)', start);
  const handler = app.slice(start, end);
  assert.match(handler, /savedCandidateValidation\(doc\)/);
  assert.match(handler, /mergeCandidateValidation\(storedValidation,verifiedValidation\)/);
  assert.match(handler, /cad\/candidates\/\$\{id\}\/validate/);
  assert.match(handler, /void loadCandidatePreviews\(doc,projectId,id,\(\)=>generation===savedProjectGeneration/);
});

test('advanced Studio controls use plain localized labels', () => {
  assert.match(localizedCopy('ui.h2.ai.assistant.settings', studio), /Místní AI asistent/);
  assert.match(localizedCopy('ui.h2.geometric.constraints', studio), /Pravidla pro rozměry/);
  assert.match(localizedCopy('ui.h2.advanced.terminal', studio), /Terminál pro vývojáře/);
  assert.doesNotMatch(studio, /§\d|ConPTY|Constraint Engine|INSUFFICIENT_DATA|AABB JSON|OpenCode CLI/);
});

test('scan upload control is a native keyboard-accessible button', () => {
  assert.match(studio, /<button[^>]*id="wizard-dropzone"[^>]*aria-describedby="wizard-upload-hint"/);
  assert.match(studio, /id="wizard-upload-hint"/);
  assert.match(studio, /<input type="file" id="wizard-file-input"/);
});

test('single and multiple scan uploads pass a sliced file without copying it into an ArrayBuffer', async () => {
  const singleStart = app.indexOf('async function uploadScanFile(file) {');
  const multiStart = app.indexOf('async function uploadMultipleScans(files) {');
  assert.notEqual(singleStart, -1);
  assert.notEqual(multiStart, -1);
  const single = app.slice(singleStart, app.indexOf('\nfunction renderMultiscanAdjustmentControls', singleStart));
  const multiple = app.slice(multiStart, app.indexOf('\nfunction ', multiStart + 10));
  assert.match(single, /'POST',\s*file\.slice\(\),\s*true/);
  assert.match(multiple, /'POST',\s*file\.slice\(\),\s*true/);
  assert.doesNotMatch(single, /file\.arrayBuffer\(\)/);
  assert.doesNotMatch(multiple, /file\.arrayBuffer\(\)/);

  const apiStart = app.indexOf('async function api(');
  const apiEnd = app.indexOf('\nconst reconstructionStageLabels=', apiStart);
  const payload = new Blob(['large scan']);
  let request;
  const sandbox = { payload, fetch: async (_url, options) => {
    request = options;
    return { ok: true, json: async () => ({ asset_id: 'scan' }) };
  } };
  vm.runInNewContext(`${app.slice(apiStart, apiEnd)}; result=api('/projects/test/upload','POST',payload,true)`, sandbox);
  await sandbox.result;
  assert.equal(request.body, payload);
  assert.equal(request.headers['Content-Type'], undefined);
});

test('stale scan uploads cannot hide a newer upload indicator', () => {
  const start = app.indexOf('function clearScanUploadProgress(generation){');
  const end = app.indexOf('\nfunction applyProjectSnapshot', start);
  assert.notEqual(start, -1);
  assert.notEqual(end, -1);
  const progress = { hidden: false, dataset: { uploadGeneration: '8' } };
  const sandbox = { $: id => id === 'wizard-upload-progress' ? progress : null };
  vm.runInNewContext(`${app.slice(start, end)}; clearScanUploadProgress(7)`, sandbox);
  assert.equal(progress.hidden, false);
  assert.equal(progress.dataset.uploadGeneration, '8');
  vm.runInNewContext(`${app.slice(start, end)}; clearScanUploadProgress(8)`, sandbox);
  assert.equal(progress.hidden, true);
  assert.equal(progress.dataset.uploadGeneration, undefined);
});

test('main scan flow does not expose an internal asset hash', () => {
  assert.doesNotMatch(app, /· SHA:/);
});

test('download cards are keyboard-accessible actions', () => {
  const start = app.indexOf('function renderWizardDownloads(recDoc) {');
  const end = app.indexOf("if ($('wizard-new-scan-btn'))", start);
  const renderer = app.slice(start, end);
  assert.match(renderer, /document\.createElement\('button'\)/);
  assert.match(renderer, /card\.type = 'button'/);
  assert.match(renderer, /bindAttribute\(card,'aria-label',\(\)=>it\.title\)/);
});

test('Studio declares its own favicon instead of requesting a missing file', () => {
  assert.match(studio, /<link rel="icon" type="image\/svg\+xml" href="data:image\/svg\+xml,/);
});
test('mirror cross uses the actual two plane normals instead of an arbitrary basis', () => {
  const { buildAxisGizmoSegments } = require('../web/symmetry-gizmo.js');
  const a = Math.SQRT1_2;
  const segments = buildAxisGizmoSegments([0, 0, 0], [0, 0, 1], 'cross', 2,
    [[a, a, 0], [-a, a, 0]]);
  assert.ok(Math.abs(segments[0][1][0] - 2*a) < 1e-10);
  assert.ok(Math.abs(segments[0][1][1] - 2*a) < 1e-10);
  assert.ok(Math.abs(segments[1][1][0] + 2*a) < 1e-10);
});

test('saved-candidate API requests abort and report a timeout', async () => {
  const start = app.indexOf('async function api(');
  const end = app.indexOf('\nconst reconstructionStageLabels=', start);
  assert.notEqual(start, -1);
  assert.notEqual(end, -1);
  let aborted = false;
  const sandbox = {
    AbortController,
    setTimeout,
    clearTimeout,
    fetch: (_url, options) => new Promise((_resolve, reject) => {
      options.signal.addEventListener('abort', () => {
        aborted = true;
        reject(Object.assign(new Error('aborted'), { name: 'AbortError' }));
      }, { once: true });
    }),
  };
  vm.runInNewContext(`${app.slice(start, end)}; result=api('/projects/test/cad/candidates/test','GET',null,false,10).catch(error=>({name:error.name}))`, sandbox);
  const outcome = await Promise.race([
    sandbox.result,
    new Promise(resolve => setTimeout(() => resolve({ name: 'Still waiting' }), 100)),
  ]);
  assert.deepEqual(JSON.parse(JSON.stringify(outcome)), { name: 'TimeoutError' });
  assert.equal(aborted, true);
});

// Project request ordering and preservation are exercised against the actual
// controller functions in test_project_library.cjs rather than their spelling.
