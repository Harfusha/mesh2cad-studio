import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { waitForViewer } from '../web/app/viewer-readiness.mts';

interface TestViewer { setPreview(data: unknown): void }

class ViewerHost extends EventTarget {
  scan2cadViewer: TestViewer | undefined;
}

test('viewer wait resolves when viewer registers after app starts', async () => {
  const host = new ViewerHost();
  const pendingViewer = waitForViewer(host);
  const viewer: TestViewer = { setPreview() {} };
  host.scan2cadViewer = viewer;
  host.dispatchEvent(new Event('scan2cad:viewer-ready'));

  assert.equal(await pendingViewer, viewer);
});

test('viewer wait returns an already registered viewer', async () => {
  const host = new ViewerHost();
  const viewer: TestViewer = { setPreview() {} };
  host.scan2cadViewer = viewer;

  assert.equal(await waitForViewer(host), viewer);
});

test('asset preview waits for viewer registration before applying its response', () => {
  const app = readFileSync(new URL('../web/app.js', import.meta.url), 'utf8');
  const preview = readFileSync(new URL('../web/app/asset-preview-loader.mts', import.meta.url), 'utf8');
  const viewer = readFileSync(new URL('../web/viewer.ts', import.meta.url), 'utf8');

  assert.match(app, /createAssetPreviewLoader/);
  assert.match(app, /waitForViewer:\(\)=>waitForViewer\(window\)/);
  assert.match(preview, /viewer\s*=\s*await deps\.waitForViewer\(\)/);
  assert.match(preview, /viewer\.setPreview\(document\)/);
  assert.match(preview, /if \(!isCurrent\(\)\) return null;/);
  assert.match(viewer, /window\.dispatchEvent\(new Event\('scan2cad:viewer-ready'\)\)/);
});

test('candidate previews wait for viewer registration before rendering API results', () => {
  const app = readFileSync(new URL('../web/app.js', import.meta.url), 'utf8');
  const preview = readFileSync(new URL('../web/app/candidate-preview.mts', import.meta.url), 'utf8');

  assert.match(app, /createCandidatePreviewLoader/);
  assert.match(app, /createCandidateModelPreviewLoader/);
  assert.match(preview, /viewer\s*=\s*await deps\.waitForViewer\(\)/);
  assert.match(app, /waitForViewer:\(\)=>waitForViewer\(window\)/);
  assert.match(preview, /viewer\.setPreview\(results\[0\]\.value\)/);
  assert.match(preview, /viewer\.setCadPreview\(results\[1\]\.value\)/);
  assert.match(preview, /viewer\.setCadPreview\(preview\)/);
});

test('viewer wait rejects readiness events without an API', async () => {
  const host = new ViewerHost();
  const pendingViewer = waitForViewer(host);
  host.dispatchEvent(new Event('scan2cad:viewer-ready'));

  await assert.rejects(pendingViewer, /without exposing its API/);
});

test('viewer wait rejects when viewer script never registers', async () => {
  await assert.rejects(waitForViewer(new ViewerHost(), 1), /did not become ready in time/);
});
