export interface FourPartReviewDependencies {
  container: HTMLElement;
  createCard(): HTMLDivElement;
  bindText(element: Element, render: () => string): void;
  translate(key: string, values?: Record<string, string | number>): string;
}

const partLabels = [
  'app.renderFourPartReview.part.1',
  'app.renderFourPartReview.part.2',
  'app.renderFourPartReview.part.3',
  'app.renderFourPartReview.part.4',
] as const;

export function renderFourPartReview(
  deps: FourPartReviewDependencies,
  counts: readonly unknown[],
  similarities: readonly unknown[],
): void {
  deps.container.replaceChildren();
  partLabels.forEach((label, index) => {
    const card = deps.createCard();
    card.className = 'wizard-card';
    const similarity = similarities[index];
    const score = similarity == null ? null : Math.round(Number(similarity) * 100);
    const count = counts[index];
    deps.bindText(card, () => `${deps.translate(label)}: ${score == null
      ? deps.translate('copy.no.evidence')
      : `${score}${deps.translate('copy.similarity')}`}${count == null
      ? '' : deps.translate('app.renderFourPartReview.points', { p1: String(count) })}`);
    deps.container.appendChild(card);
  });
}
