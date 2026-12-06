const MAX_DEVIATION_BYTES = 100_000_000;

export class ArtifactByteLimitError extends RangeError {
  constructor() {
    super('Response exceeds its byte limit.');
    this.name = 'ArtifactByteLimitError';
  }
}

export interface DeviationArtifact {
  url: string;
  sha256: string;
}

export interface DeviationHeatmapDependencies {
  fetch(url: string, init: RequestInit): Promise<Response>;
  verifyDigest(
    bytes: ArrayBuffer,
    sha256: string,
    subtleCrypto: Pick<SubtleCrypto, 'digest'> | null | undefined,
  ): Promise<string>;
  subtleCrypto(): Pick<SubtleCrypto, 'digest'> | null | undefined;
  parse(bytes: Uint8Array): unknown;
  setAvailable(available: boolean): void;
  setHeatmap(value: unknown): void;
  reportError(error: unknown): void;
}

export async function readBoundedResponse(
  response: Response,
  maximumBytes = MAX_DEVIATION_BYTES,
): Promise<Uint8Array<ArrayBuffer>> {
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  if (!response.body) throw new Error('Response body is unavailable.');

  const reader = response.body.getReader();
  const chunks: Uint8Array[] = [];
  let size = 0;
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    if (!value) continue;
    size += value.byteLength;
    if (size > maximumBytes) {
      await reader.cancel();
      throw new ArtifactByteLimitError();
    }
    chunks.push(value);
  }

  const bytes = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) {
    bytes.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return bytes;
}

function record(value: unknown): Record<string, unknown> | null {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : null;
}

export function createDeviationHeatmapLoader(deps: DeviationHeatmapDependencies) {
  let artifact: DeviationArtifact | null = null;
  let loadedHash: string | null = null;
  let requestGeneration = 0;

  function setArtifacts(value: unknown, projectId: string): void {
    const row = record(record(value)?.['deviation_heatmap.ply']);
    const id = row?.['id'];
    const url = typeof row?.['url'] === 'string'
      ? row['url']
      : typeof id === 'string' && id.length > 0
        ? `/api/v1/projects/${encodeURIComponent(projectId)}/artifacts/${encodeURIComponent(id)}`
        : '';
    const sha256 = row?.['sha256'];
    artifact = url && typeof sha256 === 'string' && sha256.length > 0 ? { url, sha256 } : null;
    loadedHash = null;
    requestGeneration++;
    deps.setAvailable(artifact !== null);
  }

  async function setMode(mode: unknown): Promise<void> {
    if (mode !== 'deviation') {
      requestGeneration++;
      return;
    }
    const selected = artifact;
    if (!selected || loadedHash === selected.sha256) return;
    const generation = ++requestGeneration;
    try {
      const response = await deps.fetch(selected.url, { credentials: 'same-origin' });
      const bytes = await readBoundedResponse(response);
      await deps.verifyDigest(bytes.buffer, selected.sha256, deps.subtleCrypto());
      const heatmap = deps.parse(bytes);
      if (generation !== requestGeneration || selected !== artifact) return;
      loadedHash = selected.sha256;
      deps.setHeatmap(heatmap);
    } catch (error) {
      if (generation === requestGeneration && selected === artifact) deps.reportError(error);
    }
  }

  return { setArtifacts, setMode };
}
