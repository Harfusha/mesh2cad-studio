import assert from 'node:assert/strict';
import test from 'node:test';
import {
  renderAxisProposal,
  renderCrossProposal,
  renderFourPartReview,
} from '../web/dist/app/cleaning-sector-review.mjs';

interface Card {
  id: string;
  className: string;
  hidden: boolean;
  textContent: string;
  render: (() => string) | undefined;
}
type Point3 = [number, number, number];

function makeCard(): Card {
  return { id: '', className: '', hidden: false, textContent: '', render: undefined };
}

test('four-part review keeps translations live and omits unavailable counts', () => {
  const cards: Card[] = [];
  const container = {
    replaceChildren: () => { cards.length = 0; },
    appendChild: (card: Card) => { cards.push(card); return card; },
  };
  let language = 'en';

  renderFourPartReview({
    container: container as unknown as HTMLElement,
    createCard: makeCard as unknown as () => HTMLDivElement,
    bindText: (element, render) => {
      const card = element as unknown as Card;
      card.render = render;
      card.textContent = render();
    },
    translate: (key, values) => `${language}:${key}${values ? `:${values['p1']}` : ''}`,
  }, [12, null, 4], [0.75, null, 0.5]);

  assert.equal(cards.length, 4);
  assert.equal(cards[0]?.className, 'wizard-card');
  assert.equal(cards[0]?.textContent, 'en:app.renderFourPartReview.part.1: 75en:copy.similarityen:app.renderFourPartReview.points:12');
  assert.equal(cards[1]?.textContent, 'en:app.renderFourPartReview.part.2: en:copy.no.evidence');
  language = 'cs';
  assert.equal(cards[0]?.render?.(), 'cs:app.renderFourPartReview.part.1: 75cs:copy.similaritycs:app.renderFourPartReview.points:12');
});

test('axis proposal updates registered controls and rejects missing axes before mutation', () => {
  const cards: Card[] = [];
  const elements = new Map<string, Card>();
  const inputs = new Map<string, { value: string }>();
  const axisState = { axisOrigin: null as Point3 | null, axisDirection: null as Point3 | null, crossNormals: [[1, 0, 0], [0, 1, 0]] as [Point3, Point3] | null };
  const appliedSpaces: string[] = [];
  let previewUpdates = 0;
  const container = {
    replaceChildren: () => { cards.length = 0; },
    appendChild: (card: Card) => { cards.push(card); return card; },
  };
  const deps = {
    container: container as unknown as HTMLElement,
    createCard: makeCard as unknown as () => HTMLDivElement,
    element: (id: string) => {
      let found = elements.get(id);
      if (!found) { found = makeCard(); elements.set(id, found); }
      return found as unknown as HTMLElement;
    },
    input: (id: string) => {
      let found = inputs.get(id);
      if (!found) { found = { value: '' }; inputs.set(id, found); }
      return found as unknown as HTMLInputElement;
    },
    axisState,
    applyCoordinateSpace: (space: string) => {
      appliedSpaces.push(space);
    },
    coordinateUnitLabel: () => 'mm',
    formatVector: (vector: unknown) => JSON.stringify(vector),
    updateAxisGizmoPreview: () => { previewUpdates += 1; },
    bindText: (element: Element | null, render: () => string) => {
      if (!element) return;
      const card = element as unknown as Card;
      card.render = render;
      card.textContent = render();
    },
    translate: (key: string, values?: Record<string, string | number>) =>
      `en:${key}${values ? `:${values['p1']}` : ''}`,
  };

  assert.equal(renderAxisProposal(deps, {}), false);
  assert.equal(renderAxisProposal(deps, { initial_axis: { origin: [1, Number.NaN, 3], direction: [0, 0, 1] } }), false);
  assert.deepEqual(appliedSpaces, []);
  assert.deepEqual(axisState.crossNormals, [[1, 0, 0], [0, 1, 0]]);

  assert.equal(renderAxisProposal(deps, {
    initial_axis: { origin: [1, 2, 3], direction: [0, 0, 1] },
    axis: { origin: [2, 3, 4], direction: [0, 0, 1] },
    coordinate_space: 'MM',
    suggested_adjustment: { translation: [1.23456, null, -2], rotation_degrees: [1.23456, 0, -0.0004] },
    sector_point_counts: [10],
    sector_profile_similarity: [0.5],
  }), true);
  assert.deepEqual(axisState.axisOrigin, [1, 2, 3]);
  assert.deepEqual(axisState.axisDirection, [0, 0, 1]);
  assert.equal(axisState.crossNormals, null);
  assert.deepEqual(appliedSpaces, ['MM']);
  assert.equal(inputs.get('clean-axis-tx')?.value, '1.2346');
  assert.equal(inputs.get('clean-axis-ty')?.value, '0.0000');
  assert.equal(inputs.get('clean-axis-rx')?.value, '1.235');
  assert.equal(elements.get('clean-axis-center')?.textContent.includes('2,3,4'), true);
  assert.equal(cards.length, 4);
  assert.equal(previewUpdates, 1);
});

test('cross proposal renders consensus and estimated geometry without claiming scanned data', () => {
  const cards: Card[] = [];
  const elements = new Map<string, Card>();
  const inputs = new Map<string, { value: string }>();
  const axisState = { axisOrigin: null as Point3 | null, axisDirection: null as Point3 | null, crossNormals: null as [Point3, Point3] | null };
  const preview: { points: unknown; label: (() => string) | undefined } = { points: null, label: undefined };
  const container = {
    replaceChildren: () => { cards.length = 0; },
    appendChild: (card: Card) => { cards.push(card); return card; },
    after: (card: Card) => { elements.set(card.id, card); },
  };
  const deps = {
    container: container as unknown as HTMLElement,
    createCard: makeCard as unknown as () => HTMLDivElement,
    createConsensus: makeCard as unknown as () => HTMLParagraphElement,
    element: (id: string) => {
      let found = elements.get(id);
      if (id === 'clean-consensus-review' && !found) return null;
      if (!found) { found = makeCard(); elements.set(id, found); }
      return found as unknown as HTMLElement;
    },
    input: (id: string) => {
      let found = inputs.get(id);
      if (!found) { found = { value: '' }; inputs.set(id, found); }
      return found as unknown as HTMLInputElement;
    },
    axisState,
    applyCoordinateSpace: () => {},
    coordinateUnitLabel: () => 'mm',
    formatVector: (vector: unknown) => JSON.stringify(vector),
    updateAxisGizmoPreview: () => {},
    setProposalPreview: (points: unknown, label: () => string) => { preview.points = points; preview.label = label; },
    appendText: (element: Element, render: () => string) => {
      const card = element as unknown as Card;
      const previous = card.render;
      card.render = () => `${previous?.() ?? card.textContent}${render()}`;
      card.textContent = card.render();
    },
    bindText: (element: Element | null, render: () => string) => {
      if (!element) return;
      const card = element as unknown as Card;
      card.render = render;
      card.textContent = render();
    },
    translate: (key: string, values?: Record<string, string | number>) =>
      `en:${key}${values ? `:${values['p1']}` : ''}`,
  };

  assert.equal(renderCrossProposal(deps, {}), false);
  assert.equal(renderCrossProposal(deps, { cross: { origin: [1, 2, 3], axis: [0, 0, 1], normals: [[1, 0, 0]] } }), false);
  assert.equal(axisState.axisOrigin, null);
  assert.equal(renderCrossProposal(deps, {
    cross: { origin: [1, 2, 3], axis: [0, 0, 1], normals: [[1, 0, 0], [0, 1, 0]] },
    coordinate_space: 'MM',
    quadrant_counts: [10, 9, 8, 7],
    quadrant_similarity: [0.9, 0.8, 0.7, 0.6],
    consensus: { group_count: 2, unknown_source_count: 3, partial_group_count: 1, partial_preview_points: [[4, 5, 6]] },
    mesh_review: { status: 'REVIEW_REQUIRED', added_face_count: 4, added_preview: [[7, 8, 9]] },
  }), true);

  assert.deepEqual(axisState.axisOrigin, [1, 2, 3]);
  assert.deepEqual(axisState.axisDirection, [0, 0, 1]);
  assert.deepEqual(axisState.crossNormals, [[1, 0, 0], [0, 1, 0]]);
  assert.equal(elements.get('clean-consensus-review')?.hidden, false);
  assert.equal(elements.get('clean-consensus-review')?.textContent.includes('app.renderCrossProposal.found.matching.groups.of.four.points.points.do:2'), true);
  assert.deepEqual(preview.points, [[7, 8, 9]]);
  assert.equal(preview.label?.().includes(':1'), true);
  assert.equal(elements.get('clean-axis-cross-view')?.hidden, false);
  assert.equal(elements.get('clean-axis-line-view')?.hidden, true);
});
