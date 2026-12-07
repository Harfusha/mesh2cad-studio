import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import {
  ArtifactByteLimitError,
  createDeviationHeatmapLoader,
  readBoundedResponse,
  type DeviationHeatmapDependencies,
} from '../web/dist/app/deviation-heatmap-loader.mjs';

function harness(overrides: Partial<DeviationHeatmapDependencies> = {}) {
  const calls: unknown[][] = [];
  const deps: DeviationHeatmapDependencies = {
    fetch: async () => new Response(new Uint8Array([1, 2, 3])),
    verifyDigest: async bytes => { calls.push(['verify', new Uint8Array(bytes)]); return 'verified'; },
    subtleCrypto: () => null,
    parse: bytes => ({ bytes: [...bytes] }),
    setAvailable: value => calls.push(['available', value]),
    setHeatmap: value => calls.push(['heatmap', value]),
    reportError: error => calls.push(['error', error]),
    ...overrides,
  };
  return { calls, loader: createDeviationHeatmapLoader(deps) };
}

test('heatmap loader verifies bytes, parses once per digest and resets on artifact change', async () => {
  let fetchCount = 0;
  const instance = harness({ fetch: async () => {
    fetchCount++;
    return new Response(new Uint8Array([4, 5, 6]));
  } });
  instance.loader.setArtifacts({ 'deviation_heatmap.ply': { url: '/artifact', sha256: 'a'.repeat(64) } }, 'project-a');
  await instance.loader.setMode('deviation');
  await instance.loader.setMode('deviation');

  assert.equal(fetchCount, 1);
  assert.deepEqual(instance.calls, [
    ['available', true], ['verify', new Uint8Array([4, 5, 6])], ['heatmap', { bytes: [4, 5, 6] }],
  ]);

  instance.loader.setArtifacts({ 'deviation_heatmap.ply': { id: 'asset/2', sha256: 'b'.repeat(64) } }, 'project/a');
  assert.equal(instance.calls.at(-1)?.[0], 'available');
  assert.equal(instance.calls.at(-1)?.[1], true);
  await instance.loader.setMode('deviation');
  assert.equal(fetchCount, 2);
  assert.deepEqual(instance.calls.filter(([kind]) => kind === 'verify').length, 2);
});

test('mode changes discard an in-flight heatmap request', async () => {
  let finish!: (response: Response) => void;
  const instance = harness({ fetch: () => new Promise(resolve => { finish = resolve; }) });
  instance.loader.setArtifacts({ 'deviation_heatmap.ply': { url: '/old', sha256: 'a'.repeat(64) } }, 'project-a');
  const loading = instance.loader.setMode('deviation');
  await instance.loader.setMode('scan');
  finish(new Response(new Uint8Array([1])));
  await loading;

  assert.equal(instance.calls.some(([kind]) => kind === 'heatmap'), false);
  assert.equal(instance.calls.some(([kind]) => kind === 'error'), false);
});

test('oversized streams are cancelled before digest verification', async () => {
  let cancelled = false;
  const response = new Response(new ReadableStream<Uint8Array>({
    start(controller) { controller.enqueue(new Uint8Array([1, 2, 3])); },
    cancel() { cancelled = true; },
  }));

  await assert.rejects(readBoundedResponse(response, 2), ArtifactByteLimitError);
  assert.equal(cancelled, true);
});

test('digest failure never publishes a parsed heatmap', async () => {
  const instance = harness({ verifyDigest: async () => { throw new Error('checksum mismatch'); } });
  instance.loader.setArtifacts({ 'deviation_heatmap.ply': { url: '/artifact', sha256: 'a'.repeat(64) } }, 'project-a');
  await instance.loader.setMode('deviation');

  assert.equal(instance.calls.some(([kind]) => kind === 'heatmap'), false);
  assert.equal(instance.calls.some(([kind]) => kind === 'error'), true);
});

test('Studio wires artifact lists and heatmap mode changes to the typed loader', () => {
  const app = readFileSync(new URL('../web/app.ts', import.meta.url), 'utf8');

  assert.match(app, /createDeviationHeatmapLoader/);
  assert.match(app, /renderDownloadLinks\(/);
  assert.match(app, /setArtifacts:\(value,projectId\)=>deviationHeatmap\.setArtifacts\(value,projectId\)/);
  assert.match(app, /void deviationHeatmap\.setMode\(event\.detail\?\.mode\)/);
});
