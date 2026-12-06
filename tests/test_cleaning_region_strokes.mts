import assert from 'node:assert/strict';
import test from 'node:test';
import {
  renderCleaningRegionStrokes,
  type CleaningRegionState,
} from '../web/app/cleaning-region-strokes.mts';

interface FakeElement {
  type: string;
  text: string;
  disabled: boolean;
  attributes: Record<string, string>;
  children: Array<FakeElement | string>;
  onclick: ((event: MouseEvent) => unknown) | null;
  replaceChildren(): void;
  append(...children: Array<FakeElement | string>): void;
}

function element(): FakeElement {
  return {
    type: '',
    text: '',
    disabled: false,
    attributes: {},
    children: [],
    onclick: null,
    replaceChildren() { this.children = []; },
    append(...children) { this.children.push(...children); },
  };
}

function fixture(state: CleaningRegionState, outlierMode = false) {
  const list = element();
  const status = element();
  const undoButton = element();
  const removals: Array<['remove' | 'keep', number]> = [];
  const previews: unknown[] = [];
  const protectedRegions: unknown[] = [];
  renderCleaningRegionStrokes({
    document: { createElement: () => element() as unknown as HTMLElement } as Pick<Document, 'createElement'>,
    list: list as unknown as HTMLElement,
    status: status as unknown as Element,
    undoButton: undoButton as unknown as HTMLButtonElement,
    state,
    outlierMode,
    canUndo: true,
    bindText(target, render) { if (target) (target as unknown as FakeElement).text = render(); },
    bindAttribute(target, name, render) { if (target) (target as unknown as FakeElement).attributes[name] = render(); },
    translate: (key, values) => key + ':' + (values?.['p1'] ?? ''),
    formatVector: point => point.join(','),
    removeStroke: (role, index) => removals.push([role, index]),
    setProposalPreview: points => previews.push(points),
    setProtectedRegions: regions => protectedRegions.push(regions),
  });
  return { list, status, undoButton, removals, previews, protectedRegions };
}

test('renders both region roles, accessibility labels, counts and protected preview', () => {
  const state: CleaningRegionState = {
    remove: [{ center: [1, 2, 3], radius: 4 }],
    keep: [{ center: [5, 6, 7], radius: 8 }],
  };
  const result = fixture(state);

  assert.equal(result.list.children.length, 2);
  const removeItem = result.list.children[0] as FakeElement;
  assert.equal(removeItem.children[0], 'ui.option.remove: · 1,2,3 · r 4');
  const removeButton = removeItem.children[2] as FakeElement;
  assert.equal(removeButton.attributes['aria-label'], 'app.renderCleaningRegionStrokes.remove.marking.5c4e2d:1');
  removeButton.onclick?.({ preventDefault() {} } as MouseEvent);
  assert.deepEqual(result.removals, [['remove', 0]]);
  assert.equal(result.undoButton.disabled, false);
  assert.equal(result.status.text, 'app.renderCleaningRegionStrokes.marked.faces.for.removal.to.keep.uncertain.faces:1');
  assert.deepEqual(result.previews, [[[1, 2, 3]]]);
  assert.deepEqual(result.protectedRegions, [[state.keep[0]]]);
});

test('outlier mode shows only protected regions and never proposes removal preview', () => {
  const state: CleaningRegionState = {
    remove: [{ center: [1, 2, 3], radius: 4 }],
    keep: [{ center: [5, 6, 7], radius: 8 }],
  };
  const result = fixture(state, true);

  assert.equal(result.list.children.length, 1);
  assert.equal((result.list.children[0] as FakeElement).children[0], 'ui.option.keep: · 5,6,7 · r 8');
  assert.equal(result.status.text, 'app.renderCleaningRegionStrokes.protected.regions.points.inside.them.will.not.be:1');
  assert.deepEqual(result.previews, []);
  assert.deepEqual(result.protectedRegions, [state.keep]);
});
