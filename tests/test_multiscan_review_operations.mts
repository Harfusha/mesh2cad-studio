import assert from 'node:assert/strict';
import test from 'node:test';
import {
  refreshPendingMultiscanReview,
  resetMultiscanSource,
} from '../web/dist/app/multiscan-review.mjs';

const current = {
  workflowId: 'workflow-1',
  revision: 4,
  sources: [{ asset_id: 'scan-a' }, { asset_id: 'scan-b' }],
  proposal: { pairwise: [{ status: 'ALIGNED' }], source_unchanged: true },
};

test('refresh restores the saved proposal and both previews for the same workflow', async () => {
  const paths: string[] = [];
  const rendered: unknown[] = [];
  const api = async (path: string): Promise<unknown> => {
    paths.push(path);
    if (path.endsWith('/preview?mode=initial')) return { preview: { id: 'initial' } };
    if (path.endsWith('/preview')) return { status: 'REVIEW_REQUIRED', revision: 6, preview: { id: 'current' } };
    return { status: 'REVIEW_REQUIRED', alignment_state: 'USER_ADJUSTED' };
  };

  await refreshPendingMultiscanReview({ api, renderReview: value => rendered.push(value) }, current, 'project-1');

  assert.deepEqual(paths, [
    '/projects/project-1/multiscan/workflow-1',
    '/projects/project-1/multiscan/workflow-1/preview',
    '/projects/project-1/multiscan/workflow-1/preview?mode=initial',
  ]);
  assert.deepEqual(rendered, [{
    status: 'REVIEW_REQUIRED', alignment_state: 'USER_ADJUSTED', revision: 6,
    preview: { id: 'current' }, initial_preview: { id: 'initial' }, workflow_id: 'workflow-1',
  }]);
});

test('refresh rejects an invalid preview before replacing the current review', async () => {
  let renders = 0;
  await assert.rejects(refreshPendingMultiscanReview({
    api: async path => path.endsWith('/preview?mode=initial')
      ? { preview: { id: 'initial' } }
      : path.endsWith('/preview')
        ? { status: 'FAILED', revision: 6, preview: { id: 'bad' } }
        : { status: 'REVIEW_REQUIRED' },
    renderReview: () => { renders += 1; },
  }, current, 'project-1'));
  assert.equal(renders, 0);
});

test('reset preserves the proposal lineage and only applies a valid server revision', async () => {
  const requests: { path: string; method: string | undefined; body: unknown }[] = [];
  const rendered: unknown[] = [];
  const updates: number[] = [];
  const api = async (path: string, method?: string, body?: unknown): Promise<unknown> => {
    requests.push({ path, method, body });
    return { status: 'REVIEW_REQUIRED', revision: 5, preview: { id: 'reset' } };
  };

  await resetMultiscanSource({
    api,
    renderReview: value => rendered.push(value),
    updateRevision: revision => updates.push(revision),
  }, current, 'project-1', 'scan-b', 4);

  assert.deepEqual(requests, [{
    path: '/projects/project-1/multiscan/workflow-1/adjust',
    method: 'POST',
    body: { expected_revision: 4, asset_id: 'scan-b', reset_to_proposal: true },
  }]);
  assert.deepEqual(updates, [5]);
  assert.deepEqual(rendered, [{
    pairwise: current.proposal.pairwise,
    source_unchanged: true,
    status: 'REVIEW_REQUIRED',
    revision: 5,
    preview: { id: 'reset' },
    sources: current.sources,
    workflow_id: 'workflow-1',
  }]);
});

test('reset rejects a stale review before sending a request', async () => {
  let requests = 0;
  await assert.rejects(resetMultiscanSource({
    api: async () => { requests += 1; return {}; },
    renderReview: () => {},
    updateRevision: () => {},
  }, current, 'project-1', 'scan-b', 3));
  assert.equal(requests, 0);
});
