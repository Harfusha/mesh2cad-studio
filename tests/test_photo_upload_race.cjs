const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const vm = require('node:vm');

const app = readFileSync(join(__dirname, '..', 'web', 'app.js'), 'utf8');
const start = app.indexOf('async function uploadReferencePhotos(');
const end = app.indexOf('\nfunction selectAsset(', start);
assert.ok(start >= 0 && end > start);

test('a photo batch stays bound to its starting project and revision', async () => {
  const requests = [];
  const context = {
    state: { project: { id: 'project-a', revision: 7 } },
    projectSelectionGeneration: 1,
    api: async path => {
      requests.push(path);
      if (requests.length === 1) {
        context.state.project = { id: 'project-b', revision: 2 };
        context.projectSelectionGeneration++;
      }
      return { revision: requests.length + 7 };
    },
    revision: () => context.state.project.revision,
    updateRevision: value => { context.state.project.revision = value; },
    refreshReferencePhotos: async () => {},
    localizedError: render => new Error(render()),
    t: key => key,
    report: () => {},
  };
  vm.runInNewContext(app.slice(start, end), context);

  await context.uploadReferencePhotos([
    { name: 'front.jpg', arrayBuffer: async () => new ArrayBuffer(1) },
    { name: 'side.jpg', arrayBuffer: async () => new ArrayBuffer(1) },
  ]);

  assert.match(requests[0], /^\/projects\/project-a\/reference-photos\?expected_revision=7/);
  assert.match(requests[1], /^\/projects\/project-a\/reference-photos\?expected_revision=8/);
  assert.equal(context.state.project.id, 'project-b');
  assert.equal(context.state.project.revision, 2);
});
