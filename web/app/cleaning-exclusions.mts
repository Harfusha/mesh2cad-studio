export type Point3 = [number, number, number];

export interface CleaningExclusion {
  center: Point3;
  radius: number;
}

export function parseCleaningExclusions(value: unknown): CleaningExclusion[] | null {
  if (!Array.isArray(value)) return null;
  const exclusions: CleaningExclusion[] = [];
  for (const item of value) {
    if (item === null || typeof item !== 'object' || Array.isArray(item)) return null;
    const region = item as Record<string, unknown>;
    const center = region['center'];
    const radius = region['radius'];
    if (!Array.isArray(center) || center.length !== 3 || typeof radius !== 'number'
      || !Number.isFinite(radius) || radius <= 0) return null;
    const coordinates: unknown[] = center;
    const [x, y, z] = coordinates;
    if (typeof x !== 'number' || !Number.isFinite(x)
      || typeof y !== 'number' || !Number.isFinite(y)
      || typeof z !== 'number' || !Number.isFinite(z)) return null;
    exclusions.push({ center: [x, y, z], radius });
  }
  return exclusions;
}

interface Dependencies {
  document: Pick<Document, 'createElement'>;
  list: HTMLElement | null;
  summary: Element | null;
  bindText(element: Element | null, render: () => string): void;
  bindAttribute(element: Element | null, name: string, render: () => string): void;
  translate(key: string, values?: Record<string, number | string>): string;
  formatVector(vector: Point3): string;
  setProtectedRegions(regions: readonly CleaningExclusion[]): void;
  markChanged(): void;
}

export function selectedCleaningExclusions(exclusions: readonly CleaningExclusion[]): CleaningExclusion[] {
  return exclusions.map(({ center, radius }) => ({ center: [...center], radius }));
}

export function renderCleaningExclusions(
  dependencies: Dependencies,
  exclusions: CleaningExclusion[],
): CleaningExclusion[] {
  const { document, list, summary, bindText, bindAttribute, translate, formatVector, setProtectedRegions, markChanged } = dependencies;
  const regions = selectedCleaningExclusions(exclusions);
  bindText(summary, () => regions.length
    ? translate('app.renderCleaningExclusions.excluded.regions.purple.outlines.are.approximate', { p1: regions.length })
    : translate('app.renderCleaningExclusions.no.regions.are.excluded'));
  if (list) {
    list.replaceChildren();
    regions.forEach((region, index) => {
      const item = document.createElement('li');
      const label = document.createElement('span');
      const button = document.createElement('button');
      bindText(label, () => translate('app.renderCleaningExclusions.region.center.radius', {
        p1: index + 1,
        p2: formatVector(region.center),
        p3: region.radius,
      }));
      button.type = 'button';
      bindText(button, () => translate('ui.option.remove'));
      bindAttribute(button, 'aria-label', () => translate('app.renderCleaningExclusions.remove.protected.region', { p1: index + 1 }));
      button.onclick = () => {
        exclusions.splice(index, 1);
        renderCleaningExclusions(dependencies, exclusions);
        markChanged();
      };
      item.append(label, button);
      list.append(item);
    });
  }
  setProtectedRegions(regions);
  return regions;
}
