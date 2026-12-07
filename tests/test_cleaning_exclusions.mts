import assert from 'node:assert/strict';
import test from 'node:test';
import {
  renderCleaningExclusions,
  selectedCleaningExclusions,
  parseCleaningExclusions,
  type CleaningExclusion,
} from '../web/app/cleaning-exclusions.mts';

interface FakeElement {
  tagName: string;
  type?: string;
  text?: string;
  attributes: Record<string, string>;
  children: FakeElement[];
  onclick: (() => void) | null;
  replaceChildren(): void;
  append(...children: FakeElement[]): void;
}

function element(tagName = 'div'): FakeElement {
  return {
    tagName,
    attributes: {},
    children: [],
    onclick: null,
    replaceChildren() { this.children = []; },
    append(...children) { this.children.push(...children); },
  };
}

test('copies exclusion centers without sharing the mutable coordinates', () => {
  const source: CleaningExclusion[] = [{ center: [1, 2, 3], radius: 4 }];
  const copy = selectedCleaningExclusions(source);
  copy[0]!.center[0] = 9;
  assert.deepEqual(source[0], { center: [1, 2, 3], radius: 4 });
});

test('parses only finite positive-radius exclusion geometry', () => {
  assert.deepEqual(parseCleaningExclusions([{ center: [1, 2, 3], radius: 4 }]), [{ center: [1, 2, 3], radius: 4 }]);
  assert.equal(parseCleaningExclusions([{ center: [1, Number.NaN, 3], radius: 4 }]), null);
  assert.equal(parseCleaningExclusions([{ center: [1, 2, Number.POSITIVE_INFINITY], radius: 4 }]), null);
  assert.equal(parseCleaningExclusions([{ center: [1, 2], radius: 4 }]), null);
  assert.equal(parseCleaningExclusions([{ center: [1, 2, 3], radius: 0 }]), null);
});

test('renders accessible localized exclusions and removes the selected region', () => {
  const list = element('ul');
  const summary = element();
  const protectedRegions: CleaningExclusion[][] = [];
  const source: CleaningExclusion[] = [{ center: [1, 2, 3], radius: 4 }, { center: [5, 6, 7], radius: 8 }];
  let changes = 0;
  const deps = {
    document: { createElement: (tag: string) => element(tag) as unknown as HTMLElement } as Pick<Document, 'createElement'>,
    list: list as unknown as HTMLElement,
    summary: summary as unknown as Element,
    bindText(target: Element | null, render: () => string) {
      const value = render();
      if (target) (target as unknown as FakeElement).text = value;
    },
    bindAttribute(target: Element | null, name: string, render: () => string) {
      if (target) (target as unknown as FakeElement).attributes[name] = render();
    },
    translate: (key: string, values?: Record<string, number | string>) => key + ':' + (values?.['p1'] ?? ''),
    formatVector: (point: [number, number, number]) => point.join(','),
    setProtectedRegions(regions: readonly CleaningExclusion[]) { protectedRegions.push([...regions]); },
    markChanged() { changes += 1; },
  };

  renderCleaningExclusions(deps, source);
  assert.equal(list.children.length, 2);
  assert.equal(list.children[0]?.children[0]?.text, 'app.renderCleaningExclusions.region.center.radius:1');
  assert.equal(list.children[0]?.children[1]?.attributes['aria-label'], 'app.renderCleaningExclusions.remove.protected.region:1');
  assert.deepEqual(protectedRegions[0], source);

  list.children[0]?.children[1]?.onclick?.();
  assert.deepEqual(source, [{ center: [5, 6, 7], radius: 8 }]);
  assert.equal(list.children.length, 1);
  assert.equal(changes, 1);
  assert.deepEqual(protectedRegions[1], source);
  assert.equal(summary.text, 'app.renderCleaningExclusions.excluded.regions.purple.outlines.are.approximate:1');
});
