import assert from 'node:assert/strict';
import test from 'node:test';
import { createPhotoResultsRenderer } from '../web/dist/app/photo-results.mjs';

class TestElement {
  className = '';
  hidden = false;
  textContent = '';
  readonly children: TestElement[] = [];

  append(...elements: TestElement[]): void { this.children.push(...elements); }
  replaceChildren(...elements: TestElement[]): void { this.children.splice(0, this.children.length, ...elements); }
}

function renderer(): { render: ReturnType<typeof createPhotoResultsRenderer>; panels: Map<string, TestElement> } {
  const panels = new Map<string, TestElement>([
    ['photo-camera-pose-result', new TestElement()],
    ['photo-region-projection-result', new TestElement()],
  ]);
  const document = { createElement: () => new TestElement() } as unknown as Document;
  const setText = (element: Element | null, render: () => string): Element | null => {
    if (element) (element as unknown as TestElement).textContent = render();
    return element;
  };
  const appendText = (element: Element | null, render: () => string): Element | null => {
    if (element) (element as unknown as TestElement).textContent += render();
    return element;
  };
  return {
    panels,
    render: createPhotoResultsRenderer({
      document,
      panel: id => panels.get(id) as unknown as HTMLElement | undefined ?? null,
      bindText: setText,
      appendText,
      translate: (key, values) => `${key}:${JSON.stringify(values ?? {})}`,
      photoPoseTitle: result => `pose:${String((result as { status?: unknown } | null)?.status ?? 'unknown')}`,
      photoProjectionTitle: result => `projection:${String((result as { status?: unknown } | null)?.status ?? 'unknown')}`,
      photoReviewHints: result => Array.isArray((result as { hints?: unknown } | null)?.hints)
        ? (result as { hints: string[] }).hints
        : [],
    }),
  };
}

test('pose result renders finite confidence, residual, hints and safe backend detail text', () => {
  const { render, panels } = renderer();
  render.renderPhotoCameraPoseResult({
    status: 'READY_FOR_REVIEW', confidence: 0.756, reprojection_error_px: { rms: 1.24 },
    hints: ['inspect calibration'], reason: '<script>ignored</script>', secret: 'not rendered',
  });
  const panel = panels.get('photo-camera-pose-result')!;
  assert.equal(panel.hidden, false);
  assert.match(panel.children[0]!.textContent, /pose:READY_FOR_REVIEW/);
  assert.match(panel.children[1]!.textContent, /76/);
  assert.match(panel.children[2]!.textContent, /1\.2/);
  assert.equal(panel.children[3]!.textContent, 'inspect calibration');
  const details = panel.children.at(-1)!;
  assert.equal(details.hidden, false);
  assert.match(details.children[1]!.textContent, /<script>ignored<\/script>/);
  assert.doesNotMatch(details.children[1]!.textContent, /secret/);
});

test('projection result renders bounded typed counts and uncertainty without trusting malformed records', () => {
  const { render, panels } = renderer();
  render.renderPhotoRegionProjectionResult({
    status: 'READY_FOR_REVIEW',
    regions: [null, {
      region_type: 'fixture', visible_face_indices: [1, 2], occluded_face_count: 3,
      ambiguous_face_indices: [4], visible_indices_truncated: true,
      partial_roi_or_image_face_uncertain: 2, roi_is_convex: false,
      degenerate_projected_face_uncertain: 1,
    }],
    unknown_regions: 5, unprojectable_face_count: 6, geometry_changed: false,
  });
  const panel = panels.get('photo-region-projection-result')!;
  assert.equal(panel.children.length, 5);
  assert.match(panel.children[2]!.textContent, /fixture/);
  assert.match(panel.children[2]!.textContent, /"p3":2,"p4":3,"p5":1/);
  assert.match(panel.children[2]!.textContent, /partly\.captured/);
  assert.match(panel.children[2]!.textContent, /not\.convex/);
  assert.match(panel.children[2]!.textContent, /no\.confirmed\.surface/);
  assert.match(panel.children[3]!.textContent, /"p1":5,"p2":6/);
  assert.match(panel.children[4]!.textContent, /unknown\.the/);
});

test('malformed result values fail closed to empty counts and generic labels', () => {
  const { render, panels } = renderer();
  render.renderPhotoRegionProjectionResult({ regions: ['invalid'], unknown_regions: Number.NaN });
  const panel = panels.get('photo-region-projection-result')!;
  assert.equal(panel.children.length, 4);
  assert.equal(panel.children[2]!.textContent, 'app.renderPhotoRegionProjectionResult.unknown.photo.regions.faces.outside.the.image.or:{"p1":0,"p2":0}');
  assert.equal(render.photoAnnotationTypeLabel('unsupported'), 'copy.region:{}');
});
