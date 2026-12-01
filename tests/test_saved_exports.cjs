const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const vm = require('node:vm');

const app = readFileSync(join(__dirname, '..', 'web', 'app.js'), 'utf8');
const start = app.indexOf("$('load-exports').onclick=");
const end = app.indexOf("$('refresh-candidates').onclick=", start);
assert.ok(start >= 0 && end > start);

test('saved exports load for the explicitly selected candidate', async () => {
  const downloads = [];
  const requests = [];
  const previews = [];
  const nodes = { 'candidate-list': { value: 'candidate-a' }, 'load-exports': {} };
  const selected = [];
  const context = {
    state: { project: { id: 'project-1' } },
    projectSelectionGeneration: 1,
    candidateSelectionGeneration: 2,
    $: id => nodes[id],
    readCandidateForReview: async (projectId, candidateId) => {
      assert.equal(projectId, 'project-1');
      requests.push(`/projects/${projectId}/cad/candidates/${candidateId}`);
      return { candidate_id: candidateId, artifacts: { step: 'a.step' } };
    },
    api: async path => {
      requests.push(path);
      return [{ candidate_id: 'candidate-a' }, { candidate_id: 'candidate-b', artifacts: { step: 'b.step' } }];
    },
    refreshCandidates: async () => [],
    renderReviewedCandidate: doc => {
      downloads.push(doc.artifacts);
      selected.push(doc.candidate_id, `summary:${doc.candidate_id}`, 'step:4');
    },
    loadCandidatePreviews: (doc, projectId, candidateId, isCurrent) => {
      assert.equal(doc.candidate_id, candidateId);
      assert.equal(isCurrent(), true);
      previews.push([projectId, candidateId]);
    },
    localizedError: render => new Error(render()),
    t: key => key,
    report: () => {},
    run: action => action(),
  };
  vm.runInNewContext(app.slice(start, end), context);

  await nodes['load-exports'].onclick();
  assert.deepEqual(downloads, [{ step: 'a.step' }]);
  assert.deepEqual(selected, ['candidate-a', 'summary:candidate-a', 'step:4']);
  assert.deepEqual(previews, [['project-1', 'candidate-a']]);
  assert.ok(requests.some(path => path.endsWith('/candidate-a')));
});
