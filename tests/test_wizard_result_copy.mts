import assert from 'node:assert/strict';
import test from 'node:test';
import { renderWizardResultCopy } from '../web/app/wizard-result-copy.mts';

function fixture(copy: { state: 'candidate' | 'open_surface'; title: string; description: string }) {
  const elements = new Map<string, { id: string; hidden: boolean; dataset: Record<string, string> }>();
  const labels = new Map<string, string>();
  const element = (id: string) => {
    const result = elements.get(id) ?? { id, hidden: false, dataset: {} };
    elements.set(id, result);
    return result;
  };
  return {
    elements,
    labels,
    render(candidate: unknown) {
      renderWizardResultCopy({
        element: id => element(id) as unknown as HTMLElement,
        bindText: (target, renderText) => { if (target) labels.set((target as HTMLElement & { id: string }).id, renderText()); },
        translate: (key, values) => `${key}:${values?.['p1'] ?? ''}`,
        locale: () => 'en-US',
        candidateResultCopy: () => copy,
      }, candidate);
    },
  };
}

test('renders candidate result copy and finite simplification estimate', () => {
  const state = fixture({ state: 'candidate', title: 'Ready', description: 'Review first.' });
  state.render({ validation: { simplification_deviation: { max_mm: 0.125 } } });

  assert.equal(state.labels.get('wizard-success-title'), 'Ready');
  assert.equal(state.labels.get('wizard-success-desc'), 'Review first.app.setWizardResultCopy.mesh.simplification.the.maximum.sampled.deviation.is.an:0.125');
  assert.equal(state.labels.get('wizard-success-icon'), '✓');
  assert.equal(state.elements.get('wizard-success-banner')?.dataset['state'], 'candidate');
  assert.equal(state.elements.get('wizard-open-surface-help')?.hidden, true);
});

test('renders open surface state and omits invalid estimates', () => {
  const state = fixture({ state: 'open_surface', title: 'Open surface', description: 'Unknown areas remain.' });
  state.render({ validation: { simplification_deviation: { max_mm: Number.POSITIVE_INFINITY } } });

  assert.equal(state.labels.get('wizard-success-icon'), '!');
  assert.equal(state.elements.get('wizard-success-banner')?.dataset['state'], 'open_surface');
  assert.equal(state.elements.get('wizard-open-surface-help')?.hidden, false);
  assert.equal(state.labels.get('wizard-success-desc'), 'Unknown areas remain.');
});
