// These regression cases explicitly exercise Czech copy; first-run English is tested in test_i18n.cjs.
require('../web/app/i18n-core.js').setLocale('cs');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const root = path.resolve(__dirname, '..');
const geometry = require('../web/unknown-region-geometry.js');

test('unknown bounds become twelve box edges without inventing surface points', () => {
  const region = { min: [1, 2, 3], max: [4, 6, 8], reason: 'OCCLUDED' };
  const edges = geometry.boxEdges(region);

  assert.equal(edges.length, 12);
  assert.ok(edges.every(([start, end]) => start.length === 3 && end.length === 3));
  assert.ok(edges.flat().every(point =>
    point.every((coordinate, axis) => coordinate === region.min[axis] || coordinate === region.max[axis])));
  assert.deepEqual(region, { min: [1, 2, 3], max: [4, 6, 8], reason: 'OCCLUDED' });
});

test('unknown bounds reject malformed or inverted ranges', () => {
  assert.throws(() => geometry.boxEdges({ min: [0, 0], max: [1, 1, 1] }), /Obrys této neznámé oblasti není platný/);
  assert.throws(() => geometry.boxEdges({ min: [2, 0, 0], max: [1, 1, 1] }), /Obrys této neznámé oblasti není platný/);
});

test('candidate unknown regions use lineage metadata and safely fall back to validation', () => {
  const lineageRegions = [{ min: [0, 0, 0], max: [1, 1, 1], reason: 'REMOVED_OR_OCCLUDED_SURFACE_UNKNOWN' }];
  assert.equal(geometry.candidateUnknownRegions({
    lineage: { unknown_regions: lineageRegions },
    validation: { unknown_regions: [] },
  }), lineageRegions);
  assert.deepEqual(geometry.candidateUnknownRegions({ validation: { unknown_regions: lineageRegions } }), lineageRegions);
  assert.deepEqual(geometry.candidateUnknownRegions({}), []);
});

test('candidate observed open boundaries use lineage metadata and fall back to validation', () => {
  const boundaries = [{ min: [0, 0, 0], max: [1, 2, 0], edge_count: 14 }];
  assert.equal(geometry.candidateObservedOpenBoundaries({
    lineage: { observed_open_boundaries: boundaries },
    validation: { observed_open_boundaries: [] },
  }), boundaries);
  assert.deepEqual(geometry.candidateObservedOpenBoundaries({
    validation: { observed_open_boundaries: boundaries },
  }), boundaries);
  assert.deepEqual(geometry.candidateObservedOpenBoundaries({}), []);
});

test('classic Studio scripts do not redeclare a shared global binding', () => {
  const geometryScript = fs.readFileSync(path.join(root, 'web', 'unknown-region-geometry.js'), 'utf8');
  const multiscanScript = fs.readFileSync(path.join(root, 'web', 'multiscan-review.js'), 'utf8');

  assert.doesNotThrow(() => vm.runInNewContext(`${geometryScript}\n${multiscanScript}`, { Scan2CADI18n: require('../web/app/i18n-core.js') }));
});

test('studio loads unknown-region geometry before viewer and exposes its layer toggle', () => {
  const html = fs.readFileSync(path.join(root, 'web', 'index.html'), 'utf8');
  const viewer = fs.readFileSync(path.join(root, 'web', 'viewer.js'), 'utf8');
  const app = fs.readFileSync(path.join(root, 'web', 'app.js'), 'utf8');
  const geometryScript = html.indexOf('unknown-region-geometry.js');
  const viewerScript = html.indexOf('viewer.js');

  assert.ok(geometryScript >= 0 && viewerScript > geometryScript);
  assert.match(html, /data-view-layer="unknown"/);
  assert.match(html, /scan-unknown-regions/);
  assert.match(viewer, /setUnknownRegions\(regions\)/);
  assert.match(viewer, /renderUnknownRegions\(\)/);
  assert.match(viewer, /setObservedOpenBoundaries\(regions\)/);
  assert.ok(Object.values(require('../web/app/locales/messages.js').cs).some(value => value.includes('Pozorovaný okraj skenu')));
  assert.equal((app.match(/setUnknownRegions\(window\.Scan2CADUnknownRegionGeometry\?\.candidateUnknownRegions\(doc\)\|\|\[\]\)/g) || []).length, 2);
  assert.equal((app.match(/setObservedOpenBoundaries\(window\.Scan2CADUnknownRegionGeometry\?\.candidateObservedOpenBoundaries\(doc\)\|\|\[\]\)/g) || []).length, 2);
  assert.match(app, /setUnknownRegions\(result\.unknown_regions/);
  assert.match(app, /setUnknownRegions\(window\.Scan2CADUnknownRegionGeometry\?\.candidateUnknownRegions\(recDoc\)/);
  assert.match(app, /setObservedOpenBoundaries\(window\.Scan2CADUnknownRegionGeometry\?\.candidateObservedOpenBoundaries\(recDoc\)/);
});
