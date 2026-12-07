import assert from 'node:assert/strict';
import test from 'node:test';
import {
  createArtifactDownloader,
  renderDownloadLinks,
  type ArtifactDownloaderOptions,
} from '../web/app/artifact-downloader.mts';

interface FakeAnchor {
  href: string;
  download: string;
  clicks: number;
  onclick: ((event: MouseEvent) => void | Promise<void>) | null;
  click(): void;
}

function fixture(overrides: Partial<ArtifactDownloaderOptions> = {}) {
  const anchor: FakeAnchor = { href: '', download: '', clicks: 0, onclick: null, click() { anchor.clicks += 1; } };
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

test('renders export links and routes clicks through integrity-checked downloads', async () => {
  const anchors: FakeAnchor[] = [];
  const children: FakeAnchor[] = [];
  const labels: string[] = [];
  const downloads: unknown[][] = [];
  const artifactSetups: unknown[][] = [];
  const reportErrors: unknown[] = [];
  renderDownloadLinks({
    document: { createElement: () => {
      const anchor: FakeAnchor = { href: '', download: '', clicks: 0, onclick: null, click() { anchor.clicks += 1; } };
      anchors.push(anchor);
      return anchor as unknown as HTMLAnchorElement;
    } } as Pick<Document, 'createElement'>,
    container: {
      append: (...nodes: Node[]) => children.push(...nodes as unknown as FakeAnchor[]),
      replaceChildren: (...nodes: Node[]) => { children.splice(0, children.length, ...nodes as unknown as FakeAnchor[]); },
    },
    artifacts: { 'model.step': { url: '/artifact/1', sha256: 'digest' } },
    projectId: 'project-1',
    setArtifacts: (...values) => artifactSetups.push(values),
    bindText: (_element, render) => labels.push(render()),
    download: async (...values) => { downloads.push(values); },
    reportError: error => reportErrors.push(error),
  });

  assert.deepEqual(artifactSetups, [[{ 'model.step': { url: '/artifact/1', sha256: 'digest' } }, 'project-1']]);
  assert.equal(anchors[0]?.href, '#');
  assert.deepEqual(labels, ['model.step']);
  assert.deepEqual(children, [anchors[0]]);
  let prevented = false;
  await anchors[0]?.onclick?.({ preventDefault() { prevented = true; } } as MouseEvent);
  assert.equal(prevented, true);
  assert.deepEqual(downloads, [['/artifact/1', 'model.step', 'digest', true]]);
  assert.deepEqual(reportErrors, []);
});

test('reports download-link failures through the established friendly error path', async () => {
  const errors: unknown[] = [];
  const anchors: FakeAnchor[] = [];
  renderDownloadLinks({
    document: { createElement: () => {
      const anchor: FakeAnchor = { href: '', download: '', clicks: 0, onclick: null, click() { anchor.clicks += 1; } };
      anchors.push(anchor);
      return anchor as unknown as HTMLAnchorElement;
    } } as Pick<Document, 'createElement'>,
    container: { append() {}, replaceChildren() {} },
    artifacts: { 'model.step': { url: '/artifact/1' } },
    projectId: 'project-1',
    setArtifacts() {},
    bindText() {},
    download: async () => { throw new Error('integrity failure'); },
    reportError: error => errors.push(error),
  });

  await anchors[0]?.onclick?.({ preventDefault() {} } as MouseEvent);
  assert.equal(errors.length, 1);
  assert.equal(errors[0] instanceof Error && errors[0].message, 'integrity failure');
});

test('ignores malformed artifact collections without creating unsafe download links', () => {
  const errors: unknown[] = [];
  const anchors: FakeAnchor[] = [];
  renderDownloadLinks({
    document: { createElement: () => {
      const anchor: FakeAnchor = { href: '', download: '', clicks: 0, onclick: null, click() { anchor.clicks += 1; } };
      anchors.push(anchor);
      return anchor as unknown as HTMLAnchorElement;
    } } as Pick<Document, 'createElement'>,
    container: { append() {}, replaceChildren() {} },
    artifacts: { 'model.step': { url: 42 } } as unknown as Readonly<Record<string, { url: string }>>,
    projectId: 'project-1',
    setArtifacts() {},
    bindText() {},
    download: async () => {},
    reportError: error => errors.push(error),
  });

  assert.equal(anchors.length, 0);
  assert.equal(errors.length, 1);
});

test('keeps artifact state current when the download container is absent', () => {
  const states: unknown[][] = [];
  renderDownloadLinks({
    document: { createElement: () => { throw new Error('no links should be created'); } } as Pick<Document, 'createElement'>,
    container: null,
    artifacts: {},
    projectId: 'project-1',
    setArtifacts: (...values) => states.push(values),
    bindText() {},
    download: async () => {},
    reportError: error => { throw error; },
  });

  assert.deepEqual(states, [[{}, 'project-1']]);
});
