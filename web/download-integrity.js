(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root) root.Scan2CADDownloadIntegrity = api;
})(typeof globalThis !== 'undefined' ? globalThis : null, function () {
  function integrityError(code) {
    const error = new Error(code);
    error.code = code;
    return error;
  }

  async function verifyArtifactDigest(bytes, expectedSha256, subtleCrypto = globalThis.crypto?.subtle) {
    if (typeof expectedSha256 !== 'string' || expectedSha256.length === 0) {
      throw integrityError('DOWNLOAD_CHECKSUM_MISSING');
    }
    if (!/^[a-f0-9]{64}$/i.test(expectedSha256)) {
      throw integrityError('DOWNLOAD_CHECKSUM_INVALID');
    }
    if (!subtleCrypto || typeof subtleCrypto.digest !== 'function') {
      throw integrityError('DOWNLOAD_CHECK_UNAVAILABLE');
    }

    let digest;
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

  return { verifyArtifactDigest };
});
