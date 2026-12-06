import assert from 'node:assert/strict';
import test from 'node:test';
import { clearDraft, type DraftCleaningState, type DraftUiState } from '../web/app/clear-draft.mts';

interface FakeElement {
  id: string;
  hidden: boolean;
  value: string;
  checked: boolean;
  disabled: boolean;
  className: string;
  onclick: ((event: MouseEvent) => unknown) | null;
  children: unknown[];
  replaceChildren(...children: unknown[]): void;
}

function fakeElement(id: string): FakeElement {
  return {
    id, hidden: false, value: 'old', checked: true, disabled: false, className: 'old', onclick: () => {},
    children: ['old'],
    replaceChildren(...children) { this.children = children; },
  };
}

test('clears draft state, review controls, generated exports and cleaning state', () => {
  const state: DraftUiState = {
    proposal: { id: 'proposal' }, candidate: { id: 'candidate' },
    designProposal: { id: 'design' }, cleanWorkflow: { id: 'cleaning' },
  };
  const cleaning: DraftCleaningState = {
    axisOrigin: [1, 2, 3], axisDirection: [0, 0, 1], crossNormals: [[1, 0, 0], [0, 1, 0]],
    basePlanePoint: [1, 2, 3], basePlaneNormal: [0, 0, 1], exclusions: [{ center: [4, 5, 6], radius: 2 }],
  };
  const ids = [
    'wizard-model-identity', 'da-report', 'da-mounts', 'da-build-confirm', 'da-unknown-ack', 'da-validation',
    'da-downloads', 'candidate-list', 'rebuild-params', 'unlock-edited', 'rebuild-confirm', 'lineage',
    'proposal', 'params', 'clean-review', 'clean-backend-details', 'clean-comparison', 'clean-mask-controls',
    'clean-confirm-wrap', 'clean-confirm-faces', 'clean-confirm', 'clean-download', 'validation', 'downloads',
    'pro-export-hub', 'hub-code-editor', 'hub-review-script-result', 'hub-code-status', 'hub-code-deviation-badge',
    'hub-export-step', 'hub-export-stl', 'hub-export-dxf', 'hub-export-script', 'hub-copy-script',
    'metric-extents', 'metric-volume',
  ];
  const elements = new Map(ids.map(id => [id, fakeElement(id)]));
  const messages = new Map<string, () => string>();
  const generations: string[] = [];
  let controlsUpdated = 0;
  clearDraft({
    state,
    cleaning,
    incrementDesignGeneration: () => generations.push('design'),
    incrementExportHubGeneration: () => generations.push('exports'),
    element: id => elements.get(id) as unknown as HTMLElement ?? null,
    valueControl: id => elements.get(id) as unknown as HTMLInputElement ?? null,
    checkbox: id => elements.get(id) as unknown as HTMLInputElement ?? null,
    disabledControl: id => elements.get(id) ?? null,
    bindText: (target, render) => { if (target) messages.set((target as unknown as FakeElement).id, render); },
    translate: key => key,
    translatedOption: (label, value) => ({ label: label(), value }) as unknown as HTMLOptionElement,
    controls: () => { controlsUpdated += 1; },
  });

  assert.deepEqual(state, { proposal: null, candidate: null, designProposal: null, cleanWorkflow: null });
  assert.deepEqual(cleaning, {
    axisOrigin: null, axisDirection: null, crossNormals: null,
    basePlanePoint: null, basePlaneNormal: null, exclusions: [],
  });
  assert.deepEqual(generations, ['design', 'exports']);
  assert.equal(controlsUpdated, 1);
  assert.equal(elements.get('candidate-list')?.children.length, 1);
  assert.equal(elements.get('hub-export-step')?.disabled, true);
  assert.equal(elements.get('da-mounts')?.value, '');
  assert.equal(elements.get('hub-code-editor')?.value, '');
  assert.equal(elements.get('hub-review-script-result')?.onclick, null);
  assert.equal(elements.get('hub-code-deviation-badge')?.className, 'hub-code-deviation-badge');
  assert.equal(elements.get('metric-volume') && messages.get('metric-volume')?.(), '—');
  assert.equal(messages.get('da-report')?.(), 'app.clearDraft.no.proposal.loaded.yet');
});
