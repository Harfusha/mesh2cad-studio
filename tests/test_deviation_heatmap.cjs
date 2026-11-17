const assert = require('node:assert/strict');
const test = require('node:test');
const { parseDeviationPly } = require('../web/deviation-heatmap.js');

function ply(rows, count = rows.length) {
  return Buffer.from(`ply\nformat ascii 1.0\nelement vertex ${count}\nproperty float x\nproperty float y\nproperty float z\nproperty uchar red\nproperty uchar green\nproperty uchar blue\nend_header\n${rows.join('\n')}\n`);
}

test('reads bounded colored points and reports known millimeter scale', () => {
  const result = parseDeviationPly(ply(['1 2 3 0 0 127', '-1 0 4 255 0 0']));
  assert.deepEqual(result.points, [[1, 2, 3], [-1, 0, 4]]);
  assert.equal(result.maxDeviationMm, 0.2);
  assert.equal(result.points.length, 2);
});

test('rejects binary, malformed, and oversized artifacts', () => {
  assert.throws(() => parseDeviationPly(Buffer.from('ply\nformat binary_little_endian 1.0\n')), /FORMAT/);
  assert.throws(() => parseDeviationPly(ply(['NaN 0 0 0 0 0'])), /VERTEX/);
  assert.throws(() => parseDeviationPly(Buffer.alloc(100_000_001)), /SIZE/);
});

test('samples large point sets to the viewer cap', () => {
  const rows = Array.from({ length: 6000 }, (_, index) => `${index} 0 0 0 0 127`);
  const result = parseDeviationPly(ply(rows));
  assert.equal(result.points.length, 5000);
  assert.equal(result.totalCount, 6000);
});
