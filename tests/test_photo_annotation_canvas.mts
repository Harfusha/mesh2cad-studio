import assert from 'node:assert/strict';
import test from 'node:test';
import { drawPhotoAnnotationCanvas, type PhotoAnnotationCanvasInput } from '../web/app/photo-annotation-canvas.mts';

function harness(overrides: Partial<PhotoAnnotationCanvasInput> = {}) {
  const operations: Array<{ name: string; args: unknown[] }> = [];
  const context = {
    clearRect: (...args: unknown[]) => operations.push({ name: 'clearRect', args }),
    drawImage: (...args: unknown[]) => operations.push({ name: 'drawImage', args }),
    beginPath: () => operations.push({ name: 'beginPath', args: [] }),
    moveTo: (...args: unknown[]) => operations.push({ name: 'moveTo', args }),
    lineTo: (...args: unknown[]) => operations.push({ name: 'lineTo', args }),
    closePath: () => operations.push({ name: 'closePath', args: [] }),
    stroke: () => operations.push({ name: 'stroke', args: [] }),
    setLineDash: (...args: unknown[]) => operations.push({ name: 'setLineDash', args }),
    arc: (...args: unknown[]) => operations.push({ name: 'arc', args }),
    fill: () => operations.push({ name: 'fill', args: [] }),
    fillText: (...args: unknown[]) => operations.push({ name: 'fillText', args }),
    strokeStyle: '', fillStyle: '', lineWidth: 0, font: '',
  };
  const canvas = { width: 400, height: 200, getContext: () => context } as unknown as HTMLCanvasElement;
  const saveButton = { disabled: false } as HTMLButtonElement;
  const count = { textContent: '' } as HTMLElement;
  const renders: string[] = [];
  drawPhotoAnnotationCanvas({
    canvas,
    image: {} as CanvasImageSource,
    annotations: [{ region_type: 'fixture', polygon: [[0.1, 0.1], [0.2, 0.1], [0.2, 0.3]], scan_correspondences: [] }],
    points: [[0.4, 0.2], [0.6, 0.2], [0.5, 0.8]],
    correspondences: [{ image_point: [0.3, 0.4], scan_point_mm: [1, 2, 3] }],
    saveButton,
    correspondenceCount: count,
    bindText: (element, render) => { renders.push(render()); return element; },
    translate: (key, params = {}) => `${key}:${params['p1'] ?? ''}:${params['p2'] ?? ''}`,
    ...overrides,
  });
  return { operations, saveButton, count, renders };
}

test('draws normalized tuple points and annotations at canvas pixel positions', () => {
  const subject = harness();
  assert(subject.operations.some(operation => operation.name === 'moveTo' && operation.args[0] === 40 && operation.args[1] === 20));
  assert(subject.operations.some(operation => operation.name === 'lineTo' && operation.args[0] === 80 && operation.args[1] === 20));
  assert(subject.operations.some(operation => operation.name === 'arc' && operation.args[0] === 120 && operation.args[1] === 80));
  assert(subject.operations.some(operation => operation.name === 'fillText' && operation.args[0] === '1'));
  assert.equal(subject.saveButton.disabled, true);
  assert.match(subject.renders[0]!, /app.drawPhotoAnnotationCanvas.of.6.points:1:/);
  assert.equal(harness({ correspondences: [] }).saveButton.disabled, false);
});

test('rejects malformed coordinates and incomplete correspondences for saving', () => {
  const invalid = harness({ points: [[0.1, 0.2], [Number.NaN, 0.2], [0.3, 0.4]] });
  assert.equal(invalid.saveButton.disabled, true);

  const incomplete = harness({ correspondences: Array.from({ length: 5 }, () => ({ image_point: [0.2, 0.3] })) });
  assert.equal(incomplete.saveButton.disabled, true);
  assert.match(incomplete.renders[0]!, /:5:/);
});

test('ignores malformed persisted annotations and correspondence points safely', () => {
  const subject = harness({
    annotations: [{ region_type: 'fixture', polygon: 'bad', scan_correspondences: [{ image_point: [Infinity, 0.2] }] }],
    correspondences: [{ image_point: [0.2], scan_point_mm: [1, 2, 3] }],
  });
  assert.equal(subject.operations.some(operation => operation.name === 'lineTo'), true);
  assert.equal(subject.operations.some(operation => operation.name === 'fillText'), false);
  assert.equal(subject.saveButton.disabled, true);
});

test('does nothing until an image and a measurable canvas are ready', () => {
  const noImage = harness({ image: null });
  assert.deepEqual(noImage.operations, []);
  const noSize = harness({ canvas: { width: 0, height: 200, getContext: () => ({}) } as unknown as HTMLCanvasElement });
  assert.deepEqual(noSize.operations, []);
});
