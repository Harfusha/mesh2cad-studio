import assert from 'node:assert/strict';
import test from 'node:test';
import { renderFourPartReview } from '../web/dist/app/cleaning-sector-review.mjs';

interface Card {
  className: string;
  textContent: string;
  render: (() => string) | undefined;
}

function makeCard(): Card {
  return { className: '', textContent: '', render: undefined };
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
