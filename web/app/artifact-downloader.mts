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

export interface DownloadArtifact {
  url: string;
  sha256?: unknown;
}

export interface DownloadLinksDependencies {
  document: Pick<Document, 'createElement'>;
  container: Pick<HTMLElement, 'append' | 'replaceChildren'> | null;
  artifacts: unknown;
  projectId: string;
  setArtifacts(artifacts: unknown, projectId: string): void;
  bindText(element: Element, render: () => string): void;
  download(url: string, filename: string, sha256: unknown, integrityRequired: boolean): Promise<void>;
  reportError(error: unknown): void;
}

function record(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

export function renderDownloadLinks(dependencies: DownloadLinksDependencies): void {
  const { document, container, artifacts, projectId, setArtifacts, bindText, download, reportError } = dependencies;
  setArtifacts(artifacts, projectId);
  container?.replaceChildren();
  if (!container) return;
  const entries = record(artifacts);
  if (!entries) {
    if (artifacts !== null && artifacts !== undefined) reportError(new TypeError('Download artifacts must be an object.'));
    return;
  }
  for (const [filename, value] of Object.entries(entries)) {
    const item = record(value);
    if (typeof item?.['url'] !== 'string' || item['url'].length === 0) {
      reportError(new TypeError(`Download artifact ${filename} has no URL.`));
      continue;
    }
    const digest = item['sha256'];
    const artifact: DownloadArtifact = digest === undefined
      ? { url: item['url'] }
      : { url: item['url'], sha256: digest };
    const anchor = document.createElement('a');
    anchor.href = '#';
    bindText(anchor, () => filename);
    anchor.onclick = async event => {
      event.preventDefault();
      try {
        await download(artifact.url, filename, artifact.sha256, true);
      } catch (error: unknown) {
        reportError(error);
      }
    };
    container.append(anchor);
  }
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
