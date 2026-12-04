import assert from 'node:assert/strict';
import test from 'node:test';
import {
  createArtifactDownloader,
  type ArtifactDownloaderOptions,
} from '../web/app/artifact-downloader.mts';

interface FakeAnchor {
  href: string;
  download: string;
  clicks: number;
  click(): void;
}

function fixture(overrides: Partial<ArtifactDownloaderOptions> = {}) {
  const anchor: FakeAnchor = { href: '', download: '', clicks: 0, click() { anchor.clicks += 1; } };
  const report: string[] = [];
  const timers: { callback: () => void; delay: number }[] = [];
  const revoked: string[] = [];
  const verified: { expected: unknown; bytes: number }[] = [];
  const downloader = createArtifactDownloader({
    fetch: async () => new Response('model bytes'),
    document: { createElement: () => anchor as unknown as HTMLAnchorElement } as Pick<Document, 'createElement'>,
    url: {
      createObjectURL: () => 'blob:verified-model',
      revokeObjectURL: value => revoked.push(value),
    },
    setTimeout: (callback, delay) => { timers.push({ callback, delay }); return 1; },
    verifyArtifactDigest: async (bytes, expected) => {
      verified.push({ expected, bytes: bytes.byteLength });
      return 'a'.repeat(64);
    },
    getSubtleCrypto: () => ({ digest: async () => new ArrayBuffer(32) }) as Pick<SubtleCrypto, 'digest'>,
    translate: (key, values) => `${key}:${values?.['p1'] ?? ''}`,
    friendlyErrorMessage: error => error instanceof Error ? `friendly:${error.message}` : '',
    report: render => report.push(render()),
    ...overrides,
  });
  return { downloader, anchor, report, timers, revoked, verified };
}

test('downloads same-origin bytes only after required digest verification', async () => {
  const fetchCalls: { url: string; credentials: RequestCredentials | undefined }[] = [];
  const state = fixture({
    fetch: async (url, init) => {
      fetchCalls.push({ url, credentials: init?.credentials });
      return new Response('model bytes');
    },
  });
  await state.downloader('/api/artifact/1', 'model.step', 'a'.repeat(64), true);
  assert.deepEqual(fetchCalls, [{ url: '/api/artifact/1', credentials: 'same-origin' }]);
  assert.deepEqual(state.verified, [{ expected: 'a'.repeat(64), bytes: 11 }]);
  assert.equal(state.anchor.href, 'blob:verified-model');
  assert.equal(state.anchor.download, 'model.step');
  assert.equal(state.anchor.clicks, 1);
  assert.deepEqual(state.report, ['app.downloadFileFromUrl.file.downloaded:model.step']);
  assert.equal(state.timers[0]?.delay, 30_000);
  state.timers[0]?.callback();
  assert.deepEqual(state.revoked, ['blob:verified-model']);
});

test('integrity failure blocks the download and reports friendly text', async () => {
  const state = fixture({
    verifyArtifactDigest: async () => { throw new Error('checksum mismatch'); },
  });
  await state.downloader('/api/artifact/2', 'model.stl', 'b'.repeat(64), true);
  assert.equal(state.anchor.clicks, 0);
  assert.deepEqual(state.report, ['friendly:checksum mismatch']);
  assert.deepEqual(state.revoked, []);
});

test('unverified downloads skip digest checks; failed HTTP requests do not create links', async () => {
  const unverified = fixture();
  await unverified.downloader('/api/model.dxf', 'model.dxf', undefined, false);
  assert.equal(unverified.verified.length, 0);
  assert.equal(unverified.anchor.clicks, 1);

  const failed = fixture({ fetch: async () => new Response('', { status: 503 }) });
  await failed.downloader('/api/artifact/3', 'model.step', 'c'.repeat(64), true);
  assert.equal(failed.anchor.clicks, 0);
  assert.deepEqual(failed.report, ['friendly:HTTP 503']);
});
