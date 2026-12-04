import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

interface Candidate extends Record<string, unknown> {
  candidate_id: string;
  artifacts?: Record<string, unknown>;
}

interface LoadButton {
  onclick?: () => Promise<void>;
}

interface SelectControl {
  value: string;
}

interface SavedExportsRuntime {
  state: { project: { id: string } };
  projectSelectionGeneration: number;
  candidateSelectionGeneration: number;
  $(id: string): LoadButton | SelectControl;
  readCandidateForReview(projectId: string, candidateId: string): Promise<Candidate>;
  api(path: string): Promise<Candidate[]>;
  refreshCandidates(): Promise<unknown[]>;
  renderReviewedCandidate(document: Candidate): void;
  loadCandidatePreviews(document: Candidate, projectId: string, candidateId: string, isCurrent: () => boolean): void;
  localizedError(render: () => string): Error;
  t(key: string): string;
  report(value: unknown): void;
  run(action: () => unknown): unknown;
}

test('saved exports load for the explicitly selected candidate', async () => {
  const downloads: Array<Record<string, unknown> | undefined> = [];
  const requests: string[] = [];
  const previews: Array<readonly [string, string]> = [];
  const selected: string[] = [];
  const list: SelectControl = { value: 'candidate-a' };
  const loadButton: LoadButton = {};
  const nodes: Record<string, LoadButton | SelectControl> = { 'candidate-list': list, 'load-exports': loadButton };
  const runtime: SavedExportsRuntime = {
    state: { project: { id: 'project-1' } },
    projectSelectionGeneration: 1,
    candidateSelectionGeneration: 2,
    $: id => nodes[id] ?? loadButton,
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
    renderReviewedCandidate: document => {
      downloads.push(document.artifacts);
      selected.push(document.candidate_id, `summary:${document.candidate_id}`, 'step:4');
    },
    loadCandidatePreviews: (document, _projectId, candidateId, isCurrent) => {
      assert.equal(document.candidate_id, candidateId);
      assert.equal(isCurrent(), true);
      previews.push([runtime.state.project.id, candidateId]);
    },
    localizedError: render => new Error(render()),
    t: key => key,
    report: () => {},
    run: action => action(),
  };
  const app = readFileSync(fileURLToPath(new URL('../web/app.js', import.meta.url)), 'utf8');
  const start = app.indexOf("$('load-exports').onclick=");
  const end = app.indexOf("$('refresh-candidates').onclick=", start);
  assert.ok(start >= 0 && end > start);
  vm.runInNewContext(app.slice(start, end), runtime as unknown as vm.Context);

  assert.ok(loadButton.onclick);
  await loadButton.onclick();
  assert.deepEqual(downloads, [{ step: 'a.step' }]);
  assert.deepEqual(selected, ['candidate-a', 'summary:candidate-a', 'step:4']);
  assert.deepEqual(previews, [['project-1', 'candidate-a']]);
  assert.ok(requests.some(path => path.endsWith('/candidate-a')));
});
