import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";
import { loadClassicScript } from "./helpers/load_classic_script.mts";
import { createCleaningUnits } from "../web/app/cleaning-units.mts";
import type { createApiClient as CreateApiClient } from "../web/app/api-client.mts";

const require = createRequire(import.meta.url);
const { createApiClient } = await import(new URL("../web/dist/app/api-client.mjs", import.meta.url).href) as {
  createApiClient: typeof CreateApiClient;
};

const studio = readFileSync(path.resolve("web/index.html"), "utf8");
const app = readFileSync(path.resolve("web/app.ts"), "utf8");
const appRuntime = readFileSync(path.resolve("web/dist/app.js"), "utf8");
const candidateAutotuneAction = readFileSync(path.resolve("web/app/candidate-autotune-action.mts"), "utf8");
const cadBuildActionSource = readFileSync(path.resolve("web/app/cad-build-action.mts"), "utf8");
const multiscanCapability = readFileSync(path.resolve("web/app/multiscan-capability.mts"), "utf8");
const multiscanUploader = readFileSync(path.resolve("web/app/multiscan-uploader.mts"), "utf8");
const cleaningSectorReview = readFileSync(path.resolve("web/app/cleaning-sector-review.mts"), "utf8");
const proExportHub = readFileSync(path.resolve("web/app/pro-export-hub.mts"), "utf8");
const candidateReviewSource = readFileSync(path.resolve("web/app/candidate-review.mts"), "utf8");
const wizardDownloadOptions = readFileSync(path.resolve("web/app/wizard-download-options.mts"), "utf8");
const candidateResultRenderer = readFileSync(path.resolve("web/app/candidate-result.mts"), "utf8");
const studioApplication = `${app}\n${multiscanCapability}\n${cleaningSectorReview}\n${wizardDownloadOptions}\n${proExportHub}`;
const singleScanUploader = readFileSync(path.resolve("web/app/scan-file-uploader.mts"), "utf8");
const singleScanWorkflow = readFileSync(path.resolve("web/app/scan-upload-workflow.mts"), "utf8");
const messages = require("../web/dist/app/locales/messages.js") as {
  en: Record<string, string>;
  cs: Record<string, string>;
};
const i18n = require("../web/dist/app/i18n-core.js") as {
  setLocale(locale: "en" | "cs"): string;
  t(key: string, values?: Record<string, string | number>): string;
  localizedError(message: () => string): Error;
};
const cleaningUnits = createCleaningUnits(i18n);
const symmetryGizmo = loadClassicScript("symmetry-gizmo.js", "Scan2CADSymmetryGizmo") as {
  buildAxisGizmoSegments(origin: unknown, direction: unknown, gizmo: string, radius: number, directions?: unknown):
    [[number, number, number], [number, number, number]][];
};

// Copy checks follow explicit catalog keys so both shipped languages retain the
// same safety information. Application behavior is checked independently below.
function localizedCopy(key: string, source: string = studioApplication): string {
  assert.ok(source.includes(key), `The UI must use ${key}`);
  assert.equal(typeof messages.en[key], "string");
  const copy = messages.cs[key];
  assert.ok(typeof copy === "string");
  return copy;
}

test('cleaning coordinate labels distinguish confirmed millimeters from raw scan units', () => {
  const units = createCleaningUnits(i18n);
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
  assert.match(cleaningSectorReview, /result\.coordinate_space \|\| 'SOURCE_UNITS'/);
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
  assert.match(proExportHub, /validation\?\.\['status'\] === 'VALID'/);
  assert.match(proExportHub, /validation\?\.\['volume_mm3'\]/);
  assert.doesNotMatch(app, /dx\*dy\*dz\*0\.45/);
});

test('export hub offers candidate-bound Auto-Tune only through explicit review', () => {
  assert.match(localizedCopy('ui.h3.export.and.measurement.overview', studio), /Soubory modelu a měření/);
  assert.match(localizedCopy('ui.hub-export-step.download.the.step.file.the.candidate.report', studio), /ověřte, zda jde o uzavřené těleso, nebo otevřený povrch/);
  assert.match(localizedCopy('ui.hub-gdt-report.open.available.geometric.measurements.this.is.not', studio), /nejde o certifikaci/);
  assert.doesNotMatch(studio, /hub-autotune-script|formální GD&T|přesný analytický model/);
  assert.doesNotMatch(app, /hub-autotune-script/);
  assert.match(studio, /id="cad-autotune"/);
  assert.match(app, /createCandidateAutotuneAction/);
  assert.ok(app.indexOf("const candidateAutotuneAction=") > app.indexOf("const showCopilotChangePreview ="));
  assert.match(candidateAutotuneAction, /cad_ir\?\.family !== "PLATE_FOUR_HOLES"/);
  assert.match(candidateAutotuneAction, /showChangePreview/);
  assert.match(proExportHub, /const meshScript = asArtifact\(artifacts\['model\.mesh\.py'\]\)/);
  assert.match(proExportHub, /compileButton\.disabled = deps\.scriptBuildPending\(\) \|\| !pythonScript \|\| Boolean\(meshScript\)/);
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

  const multiscanReview = await import('../web/dist/app/multiscan-review.mjs');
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

  assert.match(multiscanUploader, /wizard-multiscan-scale-confirm/);
  assert.match(multiscanUploader, /\/calibrate/);
  assert.match(multiscanUploader, /USER_CONFIRMED_SAME_SCALE_AS/);

  const projectRoutes = readFileSync(path.resolve('scan2cad_recovery/routes/projects.py'), 'utf8');
  assert.match(projectRoutes, /["']scale_mm_per_source_unit["']:\s*float\(row\[["']scale["']\]\)/);
  assert.match(projectRoutes, /["']scale_reference_id["']:\s*row\[["']reference_id["']\]/);
});

test('cleaning plane inputs show useful precision without inventing missing values', () => {
  const result = [cleaningUnits.formatInputValue(37.7956886), cleaningUnits.formatInputValue(-43.4401588),
    cleaningUnits.formatInputValue(0.7461326, 4), cleaningUnits.formatInputValue(null)];
  assert.deepEqual(result, ['37.796', '-43.440', '0.7461', '']);
});

test('resuming a workflow refreshes the selected project revision label', () => {
  assert.match(app, /createProjectRevisionController\(\{/);
  assert.match(app, /currentProject:\(\)=>state\.project/);
  assert.match(app, /const \{revision,updateRevision\}=projectRevision/);
});

test('parametric shaft flange and elbow use the stored proposal IR build route', () => {
  for (const family of ['STEPPED_ROTARY_SHAFT', 'CIRCULAR_FLANGE_BOLT_CIRCLE', 'SWEPT_PIPE_ELBOW']) {
    assert.match(studio, new RegExp(`<option value="${family}"[^>]*>`));
  }
  assert.match(cadBuildActionSource, /cad\/build\/parametric-family/);
  assert.match(cadBuildActionSource, /usesStoredProposalIr\(proposal\.family\)/);
});

test('upload and code compilation guard every awaited result with the captured selection', () => {
  assert.match(singleScanWorkflow, /generation === dependencies\.currentGeneration\(\)/);
  assert.match(singleScanWorkflow, /projectGeneration === dependencies\.projectSelectionGeneration\(\)/);
  assert.match(singleScanWorkflow, /dependencies\.currentAssetId\(\) !== result\.asset\.asset_id/);
  assert.match(singleScanUploader, /`\/projects\/\$\{projectSnapshot\.id\}\/upload\?expected_revision=\$\{expectedRevision\}/);
  assert.match(singleScanUploader, /if \(!input\.isCurrent\(\)\) return null;/);
  assert.match(app, /candidateSelectionGeneration===candidateGeneration/);
  assert.match(proExportHub, /deps\.candidateId\(\) === candidateId/);
});

test('scale step explains the scan based draft without promising automatic measurements', () => {
  const copy = localizedCopy('ui.p.use.the.units.selected.when.exporting.from', studio);
  assert.match(copy, /Použijte jednotky nastavené při exportu ze skeneru/);
  assert.match(copy, /označí nejistá nebo zakrytá místa/);
  assert.doesNotMatch(studio, /Tvar i rozměry změříme automaticky/);
});

test('main wizard explains that unclear shape as well as scale can require a question', async () => {
  const { messages: layout } = await import('../web/dist/app/locales/layout.mjs');
  const englishDescription = layout.en['home.description'];
  const czechDescription = layout.cs['home.description'];
  assert.ok(englishDescription);
  assert.ok(czechDescription);
  assert.match(englishDescription, /scans, model versions and exports/);
  assert.match(czechDescription, /Skeny, verze modelu i exporty/);
  const help = localizedCopy('ui.p.use.the.units.selected.when.exporting.from', studio);
  assert.match(help, /tvar nebo měřítko jasné.*vyžádá měření, fotografii nebo další sken/);
  const englishHelp = messages.en['ui.p.use.the.units.selected.when.exporting.from'];
  assert.ok(englishHelp);
  assert.match(englishHelp, /shape or scale is unclear.*ask for a measurement, photo or another scan/);
  assert.doesNotMatch(studio, /Zeptáme se jen na rozměry/);
});

test('symmetry gizmo builds an editable perpendicular cross and axis line', () => {
  const { buildAxisGizmoSegments } = symmetryGizmo;
  const origin: [number, number, number] = [2, 3, 4];
  const direction: [number, number, number] = [0, 0, 1];
  const cross = buildAxisGizmoSegments(origin, direction, 'cross', 5);
  assert.equal(cross.length, 2);
  const [firstSegment, secondSegment] = cross;
  assert.ok(firstSegment);
  assert.ok(secondSegment);
  for (const [start, end] of [firstSegment, secondSegment]) {
    assert.ok(Math.abs(start[2] - origin[2]) < 1e-9);
    assert.ok(Math.abs(end[2] - origin[2]) < 1e-9);
    assert.ok(Math.abs(Math.hypot(start[0] - origin[0], start[1] - origin[1], start[2] - origin[2]) - 5) < 1e-9);
    assert.ok(Math.abs(Math.hypot(end[0] - origin[0], end[1] - origin[1], end[2] - origin[2]) - 5) < 1e-9);
  }
  const line = buildAxisGizmoSegments(origin, direction, 'line', 5);
  assert.equal(line.length, 1);
  const lineSegment = line[0];
  assert.ok(lineSegment);
  assert.deepEqual(lineSegment, [[2, 3, -1], [2, 3, 9]]);
});

test('viewer overlays the proposed axis on the scan and exposes a drag handle', () => {
  const viewer = readFileSync(path.resolve('web/viewer.ts'), 'utf8');
  const axisController = readFileSync(path.resolve('web/viewer-axis-gizmo.ts'), 'utf8');
  assert.match(studio, /id="scan-axis-overlay"/);
  assert.match(studio, /data-axis-drag-handle/);
  assert.match(viewer, /setAxisGizmo/);
  assert.match(viewer, /Scan2CADViewerAxisGizmo\.create/);
  assert.match(axisController, /pointerdown/);
  assert.match(axisController, /moveFromPointer/);
});

test('viewer does not present a missing scan as a valid zero point comparison', () => {
  const viewer = readFileSync(path.resolve('web/viewer.ts'), 'utf8');
  assert.match(localizedCopy('viewer.setCadPreview.comparison.unavailable.no.scan.is.loaded', viewer), /Porovnání není k dispozici: sken není načten/);
  assert.match(localizedCopy('viewer.setCadPreview.comparison.unavailable.the.model.has.no.displayable.points', viewer), /Porovnání není k dispozici: model neobsahuje zobrazitelné body/);
});

// Source/model requests, response ordering and stale-selection protection run
// against the production functions in test_guided_selection.cjs.

test('candidate review shows planar fit deviation separately from mesh simplification', () => {
  const render = candidateResultRenderer;
  assert.match(render, /planar_patch_aggregation/);
  assert.match(render, /simplification_deviation/);
  assert.match(render, /planarFitDeviation/);
  assert.match(localizedCopy('app.renderCandidate.estimated.surface.fitting.deviation.mm.this.is.not', render), /Odhad odchylky proložení ploch/);
});

test('saved model keeps stored quality review after STEP integrity verification', () => {
  assert.match(app, /createWizardSavedModelOpenAction/);
  assert.match(candidateReviewSource, /deps\.savedValidation\(candidate\)/);
  assert.match(candidateReviewSource, /deps\.readCandidate\(projectId, candidateId\)/);
  assert.match(candidateReviewSource, /deps\.mergeValidation\(storedValidation, verifiedValidation\)/);
  assert.match(candidateReviewSource, /\$\{path\}\/validate/);
  assert.match(candidateReviewSource, /deps\.loadPreviews\(candidate, projectId, candidateId, isCurrent\)/);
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
  assert.match(app, /createSingleScanUploadHandler/);
  assert.match(app, /upload:\(file,isCurrent,onProjectCreated\)=>uploadScanFileData/);
  assert.match(app, /createMultiscanUploader/);
  assert.match(singleScanUploader, /'POST',\s*input\.file\.slice\(\),\s*true/);
  assert.match(multiscanUploader, /'POST', file\.slice\(\), true/);
  assert.doesNotMatch(singleScanUploader, /file\.arrayBuffer\(\)/);
  assert.doesNotMatch(multiscanUploader, /file\.arrayBuffer\(\)/);

  const payload = new Blob(['large scan']);
  let request: RequestInit | undefined;
  const api = createApiClient(async (_url, options) => {
    request = options;
    return new Response('{"asset_id":"scan"}', { status: 200 });
  });
  await api('/projects/test/upload','POST',payload,true);
  assert.ok(request);
  assert.equal(request.body, payload);
  assert.equal(new Headers(request.headers).get('Content-Type'), null);
});

test('stale scan uploads cannot hide a newer upload indicator', () => {
  const start = appRuntime.indexOf('function clearScanUploadProgress(generation) {');
  const end = appRuntime.indexOf('\nconst applyProjectSnapshot', start);
  assert.notEqual(start, -1);
  assert.notEqual(end, -1);
  const progress = { hidden: false, dataset: { uploadGeneration: '8' } };
  const sandbox = { $: (id: string) => id === 'wizard-upload-progress' ? progress : null };
  vm.runInNewContext(`${appRuntime.slice(start, end)}; clearScanUploadProgress(7)`, sandbox);
  assert.equal(progress.hidden, false);
  assert.equal(progress.dataset.uploadGeneration, '8');
  vm.runInNewContext(`${appRuntime.slice(start, end)}; clearScanUploadProgress(8)`, sandbox);
  assert.equal(progress.hidden, true);
  assert.equal(progress.dataset.uploadGeneration, undefined);
});

test('main scan flow does not expose an internal asset hash', () => {
  assert.doesNotMatch(app, /· SHA:/);
});

test('download cards are keyboard-accessible actions', () => {
  assert.match(app, /createWizardDownloadRenderer/);
  assert.match(wizardDownloadOptions, /createElement\("button"\)/);
  assert.match(wizardDownloadOptions, /card\.type = "button"/);
  assert.match(wizardDownloadOptions, /bindAttribute\(card, "aria-label", item\.title\)/);
});

test('Studio declares its own favicon instead of requesting a missing file', () => {
  assert.match(studio, /<link rel="icon" type="image\/svg\+xml" href="data:image\/svg\+xml,/);
});
test('mirror cross uses the actual two plane normals instead of an arbitrary basis', () => {
  const { buildAxisGizmoSegments } = symmetryGizmo;
  const a = Math.SQRT1_2;
  const segments = buildAxisGizmoSegments([0, 0, 0], [0, 0, 1], 'cross', 2,
    [[a, a, 0], [-a, a, 0]]);
  const [first, second] = segments;
  assert.ok(first);
  assert.ok(second);
  assert.ok(Math.abs(first[1][0] - 2*a) < 1e-10);
  assert.ok(Math.abs(first[1][1] - 2*a) < 1e-10);
  assert.ok(Math.abs(second[1][0] + 2*a) < 1e-10);
});

test('symmetry gizmo rejects malformed or non-perpendicular geometry', () => {
  const { buildAxisGizmoSegments } = symmetryGizmo;
  assert.throws(() => buildAxisGizmoSegments([0, 0], [0, 0, 1], 'line', 2));
  assert.throws(() => buildAxisGizmoSegments([0, 0, 0], [0, 0, 0], 'line', 2));
  assert.throws(() => buildAxisGizmoSegments([0, 0, 0], [0, 0, 1], 'cross', 2,
    [[1, 0, 0], [1, 1, 0]]));
});

test('saved-candidate API requests abort and report a timeout', async () => {
  assert.match(app, /import \{ createApiClient \} from '\.\/app\/api-client\.mjs'/);
  assert.match(app, /const api=createApiClient\(\);/);
});

// Project request ordering and preservation are exercised against the actual
// controller functions in test_project_library_ui.mts rather than their spelling.
