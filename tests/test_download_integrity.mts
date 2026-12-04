import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { webcrypto } from 'node:crypto';
import test from 'node:test';
import { runInNewContext } from 'node:vm';

interface DownloadIntegrityApi {
  verifyArtifactDigest(bytes: BufferSource, expectedSha256: unknown, subtleCrypto?: unknown): Promise<string>;
}

type IntegrityErrorCode = 'DOWNLOAD_CHECKSUM_MISSING' | 'DOWNLOAD_CHECKSUM_INVALID' | 'DOWNLOAD_CHECKSUM_MISMATCH' | 'DOWNLOAD_CHECK_UNAVAILABLE';

function api(): DownloadIntegrityApi {
  const script = readFileSync(new URL('../web/dist/download-integrity.js', import.meta.url), 'utf8');
  const browserWindow = {} as Window;
  const sandbox: Record<string, unknown> = { crypto: webcrypto, window: browserWindow };
  runInNewContext(script, sandbox);
  const value = browserWindow.Scan2CADDownloadIntegrity;
  if (typeof value !== 'object' || value === null || !('verifyArtifactDigest' in value)) {
    throw new Error('compiled download integrity API missing');
  }
  return value as DownloadIntegrityApi;
}

function errorHasCode(code: IntegrityErrorCode) {
  return (error: unknown): boolean => error !== null && typeof error === 'object' && 'code' in error && error.code === code;
}

const payload = new TextEncoder().encode('verified Scan2CAD download');

test('accepts an artifact whose bytes match the declared SHA-256', async () => {
  const digest = await webcrypto.subtle.digest('SHA-256', payload);
  const expected = Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('');
  assert.equal(await api().verifyArtifactDigest(payload, expected, webcrypto.subtle), expected);
});

test('rejects an artifact whose bytes do not match the declared SHA-256', async () => {
  await assert.rejects(api().verifyArtifactDigest(payload, '0'.repeat(64), webcrypto.subtle), errorHasCode('DOWNLOAD_CHECKSUM_MISMATCH'));
});

test('rejects missing and malformed artifact checksums', async () => {
  await assert.rejects(api().verifyArtifactDigest(payload, '', webcrypto.subtle), errorHasCode('DOWNLOAD_CHECKSUM_MISSING'));
  await assert.rejects(api().verifyArtifactDigest(payload, 'not-a-checksum', webcrypto.subtle), errorHasCode('DOWNLOAD_CHECKSUM_INVALID'));
});

test('fails closed when SHA-256 verification is unavailable', async () => {
  await assert.rejects(api().verifyArtifactDigest(payload, 'a'.repeat(64), null), errorHasCode('DOWNLOAD_CHECK_UNAVAILABLE'));
});
