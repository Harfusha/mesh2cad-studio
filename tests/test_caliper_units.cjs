// These regression cases explicitly exercise Czech copy; first-run English is tested in test_i18n.cjs.
require('../web/app/i18n-core.js').setLocale('cs');
const assert = require('node:assert/strict');
const test = require('node:test');
const { formatCaliperResult, boundaryPointsForPreview } = require('../web/cleaning-units.js');

test('unknown scan units are never presented as millimeters', () => {
  const message = formatCaliperResult(12.5, [3, 4, 5], 'source_units');
  assert.match(message, /jednotkách skenu/);
  assert.doesNotMatch(message, /mm/);
  assert.match(message, /odhad/i);
});

test('calibrated preview reports an estimated distance in millimeters', () => {
  const message = formatCaliperResult(12.5, [3, 4, 5], 'mm');
  assert.match(message, /12\.500 mm/);
  assert.match(message, /odhad/i);
});

test('boundary overlay follows the coordinate space of the scan preview', () => {
  assert.deepEqual(boundaryPointsForPreview([[10, 20, 30]], 'source_units', 10), [[1, 2, 3]]);
  assert.deepEqual(boundaryPointsForPreview([[10, 20, 30]], 'mm', 10), [[10, 20, 30]]);
  assert.throws(() => boundaryPointsForPreview([[10, 20, 30]], 'source_units', 0));
});
