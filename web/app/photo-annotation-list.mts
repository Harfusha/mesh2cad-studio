export interface PhotoAnnotationListInput {
  document: Pick<Document, 'createElement'>;
  list: HTMLElement | null;
  annotations: unknown;
  bindText: (element: Element | null, render: () => string) => Element | null;
  annotationTypeLabel: (value: unknown) => string;
  translate: (key: string, params?: Record<string, string | number | null | undefined>) => string;
  updateControls: () => void;
}

type JsonRecord = Record<string, unknown>;

function record(value: unknown): JsonRecord | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as JsonRecord
    : null;
}

function correspondenceCount(value: unknown): number {
  const items = record(value)?.['scan_correspondences'];
  return Array.isArray(items) ? items.length : 0;
}

export function renderPhotoAnnotationList(input: PhotoAnnotationListInput): void {
  const { list } = input;
  if (!list) return;
  list.replaceChildren();
  const annotations = Array.isArray(input.annotations)
    ? input.annotations.map(record).filter((item): item is JsonRecord => item !== null)
    : [];

  if (annotations.length === 0) {
    input.bindText(list, () => input.translate('app.renderPhotoAnnotationList.no.marked.regions.yet'));
    input.updateControls();
    return;
  }

  for (const item of annotations) {
    const row = input.document.createElement('div');
    const note = typeof item['note'] === 'string' && item['note'] ? `: ${item['note']}` : '';
    const count = correspondenceCount(item);
    input.bindText(row, () => `${input.annotationTypeLabel(item['region_type'])}${note} · ${count
      ? input.translate('app.renderPhotoAnnotationList.manual.2d.3d.correspondences', { p1: count })
      : input.translate('copy.photo.only')}`);
    list.append(row);
  }
  input.updateControls();
}
