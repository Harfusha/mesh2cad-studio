export interface PhotoAnnotationCanvasInput {
  canvas: HTMLCanvasElement | null;
  image: CanvasImageSource | null;
  annotations: unknown;
  points: unknown;
  correspondences: unknown;
  saveButton: HTMLButtonElement | null;
  correspondenceCount: HTMLElement | null;
  bindText: (element: Element | null, render: () => string) => Element | null;
  translate: (key: string, params?: Record<string, string | number | null | undefined>) => string;
}

type JsonRecord = Record<string, unknown>;
type Point2D = readonly [number, number];

const REGION_COLORS: Readonly<Record<string, string>> = {
  target_part: '#34d399',
  fixture: '#fb923c',
  intentional_feature: '#60a5fa',
  unknown: '#facc15',
};

function record(value: unknown): JsonRecord | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? value as JsonRecord
    : null;
}

function point(value: unknown): Point2D | null {
  if (!Array.isArray(value) || value.length !== 2) return null;
  const [x, y] = value;
  if (typeof x !== 'number' || !Number.isFinite(x) || x < 0 || x > 1
    || typeof y !== 'number' || !Number.isFinite(y) || y < 0 || y > 1) return null;
  return [x, y];
}

function polygon(value: unknown): Point2D[] {
  if (!Array.isArray(value) || value.length > 128) return [];
  const points = value.map(point);
  return points.every((item): item is Point2D => item !== null) ? points : [];
}

function correspondence(value: unknown): Point2D | null {
  const item = record(value);
  return point(item?.['image_point']);
}

function validCorrespondences(value: unknown): boolean {
  if (!Array.isArray(value)) return false;
  if (value.length === 0) return true;
  return value.length >= 6 && value.length <= 64 && value.every(entry => {
    const item = record(entry);
    const scanPoint = item?.['scan_point_mm'];
    return correspondence(entry) !== null && Array.isArray(scanPoint) && scanPoint.length === 3
      && scanPoint.every(coordinate => typeof coordinate === 'number' && Number.isFinite(coordinate));
  });
}

export function drawPhotoAnnotationCanvas(input: PhotoAnnotationCanvasInput): void {
  const { canvas, image } = input;
  const context = canvas?.getContext('2d');
  if (!canvas || !context || !image || !canvas.width || !canvas.height) return;

  const draftPoints = polygon(input.points);
  const rawPointCount = Array.isArray(input.points) ? input.points.length : 0;
  const rawCorrespondences = Array.isArray(input.correspondences) ? input.correspondences : [];
  const currentCorrespondences = rawCorrespondences.map(correspondence)
    .filter((item): item is Point2D => item !== null);
  const annotations = Array.isArray(input.annotations) ? input.annotations : [];

  context.clearRect(0, 0, canvas.width, canvas.height);
  context.drawImage(image, 0, 0, canvas.width, canvas.height);

  const paint = (points: readonly Point2D[], color: string, dashed = false): void => {
    if (points.length === 0) return;
    context.beginPath();
    points.forEach(([x, y], index) => {
      const pixelX = x * canvas.width;
      const pixelY = y * canvas.height;
      if (index === 0) context.moveTo(pixelX, pixelY);
      else context.lineTo(pixelX, pixelY);
    });
    if (points.length >= 3) context.closePath();
    context.strokeStyle = color;
    context.lineWidth = Math.max(2, canvas.width / 360);
    context.setLineDash(dashed ? [8, 5] : []);
    context.stroke();
    context.setLineDash([]);
    for (const [x, y] of points) {
      context.beginPath();
      context.arc(x * canvas.width, y * canvas.height, Math.max(3, canvas.width / 220), 0, Math.PI * 2);
      context.fillStyle = color;
      context.fill();
    }
  };

  for (const value of annotations) {
    const annotation = record(value);
    const savedPolygon = polygon(annotation?.['polygon']);
    if (savedPolygon.length > 0) {
      const regionType = annotation?.['region_type'];
      paint(savedPolygon, typeof regionType === 'string' ? REGION_COLORS[regionType] ?? '#fff' : '#fff');
    }
  }
  paint(draftPoints, '#e879f9', true);

  const savedCorrespondences = annotations.flatMap(value => {
    const items = record(value)?.['scan_correspondences'];
    return Array.isArray(items) ? items.map(correspondence).filter((item): item is Point2D => item !== null) : [];
  });
  for (const [index, [x, y]] of [...savedCorrespondences, ...currentCorrespondences].entries()) {
    const pixelX = x * canvas.width;
    const pixelY = y * canvas.height;
    context.beginPath();
    context.arc(pixelX, pixelY, Math.max(5, canvas.width / 180), 0, Math.PI * 2);
    context.fillStyle = '#e879f9';
    context.fill();
    context.fillStyle = '#111827';
    context.font = `${Math.max(10, canvas.width / 60)}px sans-serif`;
    context.fillText(String(index + 1), pixelX + 4, pixelY - 4);
  }

  const correspondenceCount = rawCorrespondences.length;
  const hasIncompleteCorrespondences = correspondenceCount > 0 && correspondenceCount < 6;
  if (input.saveButton) {
    input.saveButton.disabled = rawPointCount < 3 || rawPointCount > 128 || draftPoints.length !== rawPointCount
      || hasIncompleteCorrespondences || !validCorrespondences(input.correspondences);
  }
  input.bindText(input.correspondenceCount, () => input.translate('app.drawPhotoAnnotationCanvas.of.6.points', {
    p1: correspondenceCount,
    p2: correspondenceCount >= 6 ? input.translate('app.drawPhotoAnnotationCanvas.ready') : '',
  }));
}
