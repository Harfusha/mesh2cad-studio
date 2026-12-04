export interface ArtifactDownloaderOptions {
  fetch(url: string, init: RequestInit): Promise<Response>;
  document: Pick<Document, 'createElement'>;
  url: Pick<typeof URL, 'createObjectURL' | 'revokeObjectURL'>;
  setTimeout(callback: () => void, delay: number): unknown;
  verifyArtifactDigest(
    bytes: ArrayBuffer,
    expectedSha256: unknown,
    subtleCrypto: Pick<SubtleCrypto, 'digest'> | null | undefined,
  ): Promise<string>;
  getSubtleCrypto(): Pick<SubtleCrypto, 'digest'> | null | undefined;
  translate(key: string, values?: Record<string, string | number>): string;
  friendlyErrorMessage(error: unknown): string;
  report(render: () => string): void;
}

interface HttpDownloadError extends Error {
  status: number;
}

export function createArtifactDownloader(options: ArtifactDownloaderOptions) {
  const {
    fetch,
    document,
    url,
    setTimeout,
    verifyArtifactDigest,
    getSubtleCrypto,
    translate,
    friendlyErrorMessage,
    report,
  } = options;

  return async function downloadFileFromUrl(
    artifactUrl: string,
    filename: string,
    expectedSha256: unknown,
    integrityRequired = false,
  ): Promise<void> {
    try {
      const response = await fetch(artifactUrl, { credentials: 'same-origin' });
      if (!response.ok) {
        const error = new Error(`HTTP ${response.status}`) as HttpDownloadError;
        error.status = response.status;
        throw error;
      }
      const blob = await response.blob();
      if (integrityRequired) {
        await verifyArtifactDigest(await blob.arrayBuffer(), expectedSha256, getSubtleCrypto());
      }
      const objectUrl = url.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = objectUrl;
      anchor.download = filename;
      anchor.click();
      setTimeout(() => url.revokeObjectURL(objectUrl), 30_000);
      report(() => translate('app.downloadFileFromUrl.file.downloaded', { p1: filename }));
    } catch (error: unknown) {
      report(() => friendlyErrorMessage(error)
        || translate('app.downloadFileFromUrl.the.download.could.not.finish.please.try.again'));
    }
  };
}
