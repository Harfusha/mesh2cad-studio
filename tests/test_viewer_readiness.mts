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

test('asset preview waits for viewer registration before calling its API', () => {
  const app = readFileSync(new URL('../web/app.js', import.meta.url), 'utf8');
  const viewer = readFileSync(new URL('../web/viewer.ts', import.meta.url), 'utf8');

  assert.match(app, /const viewer=await waitForViewer\(window\);\s*viewer\.setPreview\(doc\);/);
  assert.match(viewer, /window\.dispatchEvent\(new Event\('scan2cad:viewer-ready'\)\)/);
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
