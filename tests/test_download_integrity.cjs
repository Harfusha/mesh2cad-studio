const assert = require('node:assert/strict');
const test = require('node:test');
const { webcrypto } = require('node:crypto');
const { verifyArtifactDigest } = require('../web/download-integrity.js');

const payload = Buffer.from('verified Scan2CAD download');

test('accepts an artifact whose bytes match the declared SHA-256', async () => {
  const digest = await webcrypto.subtle.digest('SHA-256', payload);
  const expected = Buffer.from(digest).toString('hex');

  assert.equal(await verifyArtifactDigest(payload, expected, webcrypto.subtle), expected);
});

test('rejects an artifact whose bytes do not match the declared SHA-256', async () => {
  await assert.rejects(
    verifyArtifactDigest(payload, '0'.repeat(64), webcrypto.subtle),
    (error) => error.code === 'DOWNLOAD_CHECKSUM_MISMATCH',
  );
});

test('rejects missing and malformed artifact checksums', async () => {
  await assert.rejects(
    verifyArtifactDigest(payload, '', webcrypto.subtle),
    (error) => error.code === 'DOWNLOAD_CHECKSUM_MISSING',
  );
  await assert.rejects(
    verifyArtifactDigest(payload, 'not-a-checksum', webcrypto.subtle),
    (error) => error.code === 'DOWNLOAD_CHECKSUM_INVALID',
  );
});

test('fails closed when SHA-256 verification is unavailable', async () => {
  await assert.rejects(
    verifyArtifactDigest(payload, 'a'.repeat(64), null),
    (error) => error.code === 'DOWNLOAD_CHECK_UNAVAILABLE',
  );
});
