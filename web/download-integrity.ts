(() => {
type IntegrityErrorCode =
  | 'DOWNLOAD_CHECKSUM_MISSING'
  | 'DOWNLOAD_CHECKSUM_INVALID'
  | 'DOWNLOAD_CHECKSUM_MISMATCH'
  | 'DOWNLOAD_CHECK_UNAVAILABLE';

interface IntegrityError extends Error {
  code: IntegrityErrorCode;
}

function integrityError(code: IntegrityErrorCode): IntegrityError {
  const error = new Error(code) as IntegrityError;
  error.code = code;
  return error;
}

async function verifyArtifactDigest(
  bytes: BufferSource,
  expectedSha256: unknown,
  subtleCrypto: Pick<SubtleCrypto, 'digest'> | null | undefined = globalThis.crypto?.subtle,
): Promise<string> {
  if (typeof expectedSha256 !== 'string' || expectedSha256.length === 0) {
    throw integrityError('DOWNLOAD_CHECKSUM_MISSING');
  }
  if (!/^[a-f0-9]{64}$/i.test(expectedSha256)) {
    throw integrityError('DOWNLOAD_CHECKSUM_INVALID');
  }
  if (!subtleCrypto || typeof subtleCrypto.digest !== 'function') {
    throw integrityError('DOWNLOAD_CHECK_UNAVAILABLE');
  }

  let digest: ArrayBuffer;
  try {
    digest = await subtleCrypto.digest('SHA-256', bytes);
  } catch {
    throw integrityError('DOWNLOAD_CHECK_UNAVAILABLE');
  }

  const actualSha256 = Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('');
  if (actualSha256 !== expectedSha256.toLowerCase()) {
    throw integrityError('DOWNLOAD_CHECKSUM_MISMATCH');
  }
  return actualSha256;
}

if (typeof window !== 'undefined') window.Scan2CADDownloadIntegrity = { verifyArtifactDigest };
})();
