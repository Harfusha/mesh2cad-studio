import assert from 'node:assert/strict';
import test from 'node:test';
import { invalidateDesignProposal } from '../web/app/design-proposal-invalidation.mts';

test('invalidating a design proposal clears stale inputs and asks for a fresh proposal', () => {
  const state = { designProposal: { design_proposal_id: 'proposal-1' } as unknown };
  const values = new Map<string, { value: string; checked: boolean }>([
    ['da-mounts', { value: '1,2\n3,4', checked: false }],
    ['da-build-confirm', { value: '', checked: true }],
    ['da-unknown-ack', { value: '', checked: true }],
  ]);
  const labels = new Map<string, string>();
  let generation = 0;
  let controlsUpdated = 0;
  let downloadsCleared = 0;

  invalidateDesignProposal({
    state,
    advanceGeneration: () => { generation += 1; },
    element: id => ({ id } as unknown as Element),
    valueControl: id => values.get(id)! as unknown as HTMLInputElement,
    checkbox: id => values.get(id)! as unknown as HTMLInputElement,
    bindText: (element, render) => { labels.set((element as Element & { id: string }).id, render()); },
    translate: key => key,
    clearDownloads() { downloadsCleared += 1; },
    controls: () => { controlsUpdated += 1; },
  });

  assert.equal(generation, 1);
  assert.equal(controlsUpdated, 1);
  assert.equal(downloadsCleared, 1);
  assert.equal(state.designProposal, null);
  assert.equal(values.get('da-mounts')?.value, '');
  assert.equal(values.get('da-build-confirm')?.checked, false);
  assert.equal(values.get('da-unknown-ack')?.checked, false);
  assert.equal(labels.get('da-report'), 'app.invalidateDesign.settings.changed.preview.the.proposal.again');
  assert.equal(labels.get('da-validation'), 'app.invalidateDesign.changed.settings.require.a.new.proposal');
});
