// These regression cases explicitly exercise Czech copy; first-run English is tested in test_i18n.cjs.
require('../web/app/i18n-core.js').setLocale('cs');
const assert = require('node:assert/strict');
const test = require('node:test');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');

const { listPendingMultiscanReviews, resolveConfirmedMultiscanAsset, originalScanAssetIds, confirmedCommonScanScale, confirmedMultiscanCandidateReadiness } = require('../web/multiscan-review.js');
const studio = readFileSync(join(__dirname, '..', 'web', 'index.html'), 'utf8');
const app = readFileSync(join(__dirname, '..', 'web', 'app.js'), 'utf8');
const apiSource = readFileSync(join(__dirname, '..', 'scan2cad_recovery', 'api.py'), 'utf8');
const scansRouteSource = readFileSync(join(__dirname, '..', 'scan2cad_recovery', 'routes', 'scans.py'), 'utf8');
const mcpSource = readFileSync(join(__dirname, '..', 'scan2cad_recovery', 'mcp_server.py'), 'utf8');

test('saved project offers only pending multiscan reviews and retains their source identities', () => {
  const items = [
    {
      id: 'older', type: 'MULTISCAN_REGISTRATION', status: 'REVIEW_REQUIRED',
      updated_at: '2026-11-10T08:00:00Z',
      payload: { sources: [{ asset_id: 'a', original_name: 'front.ply' }, { asset_id: 'b', original_name: 'back.ply' }] },
    },
    {
      id: 'done', type: 'MULTISCAN_REGISTRATION', status: 'COMPLETE',
      updated_at: '2026-11-10T08:30:00Z', payload: { sources: [] },
    },
    {
      id: 'newer', type: 'MULTISCAN_REGISTRATION', status: 'REVIEW_REQUIRED',
      updated_at: '2026-11-10T09:00:00Z',
      payload: { sources: [{ asset_id: 'c', original_name: 'left.ply' }] },
    },
    {
      id: 'cleaning', type: 'SCAN_CLEANING', status: 'REVIEW_REQUIRED',
      updated_at: '2026-11-10T10:00:00Z', payload: { sources: [] },
    },
  ];

  assert.deepEqual(listPendingMultiscanReviews(items), [
    { id: 'newer', sourceAssetIds: ['c'], sourceNames: ['left.ply'], updatedAt: '2026-11-10T09:00:00Z' },
    { id: 'older', sourceAssetIds: ['a', 'b'], sourceNames: ['front.ply', 'back.ply'], updatedAt: '2026-11-10T08:00:00Z' },
  ]);
});

test('pending multiscan review accepts the flat MCP workflow status shape', () => {
  assert.deepEqual(listPendingMultiscanReviews([{
    workflow_id: 'flat-review', type: 'MULTISCAN_REGISTRATION', status: 'REVIEW_REQUIRED',
    updated_at: '2026-11-10T08:45:00Z',
    sources: [{ asset_id: 'front', original_name: 'front.ply' }, { asset_id: 'back', original_name: 'back.ply' }],
  }]), [{
    id: 'flat-review', sourceAssetIds: ['front', 'back'], sourceNames: ['front.ply', 'back.ply'],
    updatedAt: '2026-11-10T08:45:00Z',
  }]);
});

test('confirmation opens its derived scan when the asset list is briefly stale', () => {
  const existing = { asset_id: 'merged-1', original_name: 'Sloučený náhled skenů.ply' };
  assert.equal(resolveConfirmedMultiscanAsset({ derived_asset_id: 'merged-1' }, [existing]), existing);
  assert.deepEqual(resolveConfirmedMultiscanAsset({ derived_asset_id: 'merged-2' }, []), {
    asset_id: 'merged-2', original_name: 'merged-scan-preview.ply', kind: 'ply', source_kind: 'SCAN', calibrated: false,
  });
  assert.throws(() => resolveConfirmedMultiscanAsset({}, []), error =>
    error.message === 'Server nepotvrdil vytvoření sloučeného skenu. Načtěte projekt znovu a zkuste to znovu.'
  );
});

test('confirmed mesh with confirmed scale can continue directly to a CAD draft', () => {
  assert.equal(confirmedMultiscanCandidateReadiness({
    status: 'CONFIRMED', derived_asset_id: 'merged', source_unchanged: true,
    asset: { asset_id: 'merged', calibrated: true },
    surface_mesh: { status: 'READY' }, unknown_regions: 'Zakryté plochy zůstávají neznámé.',
  }), 'READY');
});

test('multiscan continuation asks for scale or mesh when evidence is insufficient', () => {
  assert.equal(confirmedMultiscanCandidateReadiness({
    status: 'CONFIRMED', derived_asset_id: 'merged', source_unchanged: true,
    asset: { asset_id: 'merged', calibrated: false },
    surface_mesh: { status: 'READY' },
  }), 'SCALE_REQUIRED');
  assert.equal(confirmedMultiscanCandidateReadiness({
    status: 'CONFIRMED', derived_asset_id: 'merged', source_unchanged: true,
    asset: { asset_id: 'merged', calibrated: true },
    surface_mesh: { status: 'MIXED_INPUTS' },
  }), 'SURFACE_MESH_REQUIRED');
});

test('later uploads reuse original scans and exclude merged or CAD-derived assets', () => {
  assert.deepEqual(originalScanAssetIds([
    { asset_id: 'front', source_kind: 'SCAN' },
    { asset_id: 'back', source_kind: 'SCAN' },
    { asset_id: 'merged', source_kind: 'SCAN' },
    { asset_id: 'cad-source', source_kind: 'DERIVED_CAD' },
  ], [{
    type: 'MULTISCAN_REGISTRATION', status: 'CONFIRMED',
    payload: { sources: [{ asset_id: 'front' }, { asset_id: 'back' }], derived_asset_id: 'merged' },
  }]), ['front', 'back']);
});

test('later uploads accept individually calibrated scans within the server scale tolerance', () => {
  const assets = [
    { asset_id: 'front', source_kind: 'SCAN', calibrated: true, scale_mm_per_source_unit: 0.8, scale_reference_id: 'measured-a' },
    { asset_id: 'back', source_kind: 'SCAN', calibrated: true, scale_mm_per_source_unit: 0.8032, scale_reference_id: 'measured-b' },
    { asset_id: 'conflict', source_kind: 'SCAN', calibrated: true, scale_mm_per_source_unit: 0.81, scale_reference_id: 'measured-c' },
  ];
  assert.deepEqual(confirmedCommonScanScale(assets, ['front', 'back'], 'front'), {
    scale_mm_per_source_unit: 0.8, reference_id: 'measured-a', source_asset_id: 'front',
  });
  assert.equal(confirmedCommonScanScale(assets, ['front', 'conflict'], 'front'), null);
});

test('saved multiscan reviews have a UI resume path with preview and revision-bound confirmation', () => {
  assert.match(studio, /id="wizard-saved-multiscan"/);
  assert.match(studio, /id="wizard-open-multiscan"/);
  assert.match(studio, /multiscan-review\.js[\s\S]*app\.js/);
  assert.match(app, /function renderMultiscanReview\(/);
  assert.match(app, /\/multiscan\/\$\{[^}]+\}\/preview/);
  assert.match(app, /expected_revision:current\.revision/);
  assert.match(app, /listPendingMultiscanReviews\(workflows\)/);
  assert.match(app, /resolveConfirmedMultiscanAsset\(result,assets\)/);
});

test('uncertain multiscan review offers rigid adjustments before explicit confirmation', () => {
  assert.match(studio, /id="wizard-multiscan-adjust-controls"/);
  assert.match(studio, /id="wizard-multiscan-adjust-apply"/);
  assert.match(app, /needs_user_input/);
  assert.match(app, /\/multiscan\/\$\{[^}]+\}\/adjust/);
  assert.match(studio, /data-i18n="ui.wizard-multiscan-confirm.confirm.alignment.and.continue"/);
  assert.equal(require('../web/app/locales/messages.js').en['ui.wizard-multiscan-confirm.confirm.alignment.and.continue'], 'Confirm alignment & continue');
  assert.match(app, /wizard-multiscan-confirm/);
  assert.match(scansRouteSource, /multiscan\/\{workflow_id\}\/adjust/);
  assert.match(mcpSource, /def multiscan_adjust\(/);
});

test('confirmed calibrated surface mesh continues into candidate creation and shared review rendering', () => {
  assert.match(app, /confirmedMultiscanCandidateReadiness\(result\)/);
  assert.match(app, /smart-gpu\/reconstruct/);
  assert.match(app, /showCandidateResult\(recDoc/);
  assert.match(app, /SURFACE_MESH_REQUIRED/);
  assert.match(app, /SCALE_REQUIRED/);
});

test('studio application script is isolated from page-global lexical bindings', () => {
  assert.match(studio, /<script\s+type="module"\s+src="[^"]*app\.js"\s*>/);
});
