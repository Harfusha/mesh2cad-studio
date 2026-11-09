const assert = require('node:assert/strict');
const test = require('node:test');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');

const studio = readFileSync(join(__dirname, '..', 'web', 'index.html'), 'utf8');
const app = readFileSync(join(__dirname, '..', 'web', 'app.js'), 'utf8');

test('cleaning coordinate labels distinguish confirmed millimeters from raw scan units', () => {
  const units = require('../web/cleaning-units.js');
  assert.equal(units.coordinateUnitLabel('MM'), 'mm');
  assert.equal(units.coordinateUnitLabel('SOURCE_UNITS'), 'jednotky skenu');
  assert.equal(units.coordinateUnitLabel(null), 'jednotky skenu');
});

test('symmetry review labels coordinates from calibration and proposal metadata', () => {
  assert.match(studio, /id="clean-coordinate-space"/);
  assert.match(studio, /data-clean-unit/);
  assert.match(app, /applyCleaningCoordinateSpace\(state\.asset\?\.calibrated\?'MM':'SOURCE_UNITS'\)/);
  assert.match(app, /result\.coordinate_space\|\|'SOURCE_UNITS'/);
  assert.match(app, /nejde o rozměry v mm/);
});

test('reference photo copy does not claim image analysis', () => {
  assert.match(studio, /Zatím samy nemění geometrii modelu/);
});

test('scale step explains the scan based draft without promising automatic measurements', () => {
  assert.match(studio, /Použijte jednotky nastavené při exportu ze skeneru/);
  assert.match(studio, /nejistá nebo zakrytá místa označíme/);
  assert.doesNotMatch(studio, /Tvar i rozměry změříme automaticky/);
});

test('main wizard explains that unclear shape as well as scale can require a question', () => {
  assert.match(studio, /Pokud nebude jasné měřítko nebo tvar, položíme konkrétní otázku/);
  assert.doesNotMatch(studio, /Pokud si nebudeme jistí měřítkem, zeptáme se/);
  assert.match(studio, /Nahrajte sken\. Připravíme návrh a ukážeme nejistá místa\. Pokud bude chybět důležitý údaj, zeptáme se\./);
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
  assert.match(viewer, /Porovnání není k dispozici: sken není načten/);
  assert.match(viewer, /Porovnání není k dispozici: model neobsahuje zobrazitelné body/);
});

test('opening a saved model loads its source scan for a real visual comparison', () => {
  assert.match(app, /const sourceAssetId=doc\.lineage\?\.source_asset_id/);
  assert.match(app, /if\(sourceAssetId\)\{try\{await loadAssetPreview\(sourceAssetId\)/);
});

test('advanced Studio controls use plain Czech instead of implementation labels', () => {
  assert.match(studio, /AI pomocník/);
  assert.match(studio, /Geometrické podmínky/);
  assert.match(studio, /Terminál pro pokročilé/);
  assert.doesNotMatch(studio, /§\d|ConPTY|Constraint Engine|INSUFFICIENT_DATA|AABB JSON|OpenCode CLI/);
});

test('scan upload control is a native keyboard-accessible button', () => {
  assert.match(studio, /<button[^>]*id="wizard-dropzone"[^>]*aria-describedby="wizard-upload-hint"/);
  assert.match(studio, /id="wizard-upload-hint"/);
  assert.match(studio, /<input type="file" id="wizard-file-input"/);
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
  assert.match(renderer, /card\.setAttribute\('aria-label', it\.title\)/);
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
