type Point3 = [number, number, number];
type RegionRole = 'remove' | 'keep';

interface RegionStroke {
  center: Point3;
  radius: number;
}

export interface CleaningRegionState {
  remove: RegionStroke[];
  keep: RegionStroke[];
}

interface Dependencies {
  document: Pick<Document, 'createElement'>;
  list: HTMLElement | null;
  status: Element | null;
  undoButton: HTMLButtonElement | null;
  state: CleaningRegionState;
  outlierMode: boolean;
  canUndo: boolean;
  bindText(element: Element | null, render: () => string): void;
  bindAttribute(element: Element | null, name: string, render: () => string): void;
  translate(key: string, values?: Record<string, number | string>): string;
  formatVector(vector: Point3): string;
  removeStroke(role: RegionRole, index: number): void;
  setProposalPreview(points: readonly Point3[]): void;
  setProtectedRegions(regions: readonly RegionStroke[]): void;
}

export function renderCleaningRegionStrokes(dependencies: Dependencies): void {
  const {
    document, list, status, undoButton, state, outlierMode, canUndo,
    bindText, bindAttribute, translate, formatVector, removeStroke, setProposalPreview, setProtectedRegions,
  } = dependencies;
  if (!list) return;
  list.replaceChildren();

  const roles: readonly RegionRole[] = outlierMode ? ['keep'] : ['remove', 'keep'];
  for (const role of roles) {
    state[role].forEach((stroke, index) => {
      const item = document.createElement('li');
      const button = document.createElement('button');
      item.append(translate(role === 'remove' ? 'ui.option.remove' : 'ui.option.keep')
        + ' · ' + formatVector(stroke.center) + ' · r ' + stroke.radius);
      button.type = 'button';
      bindText(button, () => translate('app.renderCleaningRegionStrokes.remove.marking'));
      bindAttribute(button, 'aria-label', () => translate('app.renderCleaningRegionStrokes.remove.marking.5c4e2d', { p1: index + 1 }));
      button.onclick = () => removeStroke(role, index);
      item.append(' ', button);
      list.append(item);
    });
  }

  const count = outlierMode ? state.keep.length : state.remove.length + state.keep.length;
  if (undoButton) undoButton.disabled = !canUndo;
  bindText(status, () => outlierMode
    ? count
      ? translate('app.renderCleaningRegionStrokes.protected.regions.points.inside.them.will.not.be', { p1: count })
      : translate('app.renderCleaningRegionStrokes.no.thin.features.are.protected.yet')
    : count
      ? translate('app.renderCleaningRegionStrokes.marked.faces.for.removal.to.keep.uncertain.faces', {
        p1: state.remove.length,
        p2: state.keep.length,
      })
      : translate('app.renderCleaningRegionStrokes.nothing.marked.yet'));

  if (!outlierMode && state.remove.length > 0) setProposalPreview(state.remove.map(stroke => stroke.center));
  setProtectedRegions(state.keep);
}
