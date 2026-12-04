import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';

type Point3 = [number, number, number];
interface PreviewController {
  setProposalPreview(value: unknown, description?: string | (() => string) | null): void;
  setUncertaintyPreview(value: unknown): void;
  setBoundaryPreview(value: unknown): void;
}
interface ViewerEvidenceApi {
  createPreviewController(dependencies: {
    status: Element | null;
    setProposalPoints(points: Point3[]): void;
    setUncertaintyPoints(points: Point3[]): void;
    bindText(element: Element | null, render: () => string): void;
    translate(key: string, values?: Record<string, string | number>): string;
    localizedError(message: () => string): Error;
    draw(): void;
  }): PreviewController;
}

const context = {} as vm.Context & { Scan2CADViewerEvidence?: ViewerEvidenceApi };
context['globalThis'] = context;
context['window'] = context;
vm.runInNewContext(readFileSync(path.resolve('web/dist/viewer-evidence.js'), 'utf8'), context);
const api = context['Scan2CADViewerEvidence'];
assert.ok(api);

function harness() {
  let proposal: Point3[] = [];
  let uncertainty: Point3[] = [];
  let status: (() => string) | null = null;
  let draws = 0;
  const keys: string[] = [];
  const controller = api!.createPreviewController({
    status: {} as Element,
    setProposalPoints(points) { proposal = points; },
    setUncertaintyPoints(points) { uncertainty = points; },
    bindText(_element, render) { status = render; },
    translate(key, values) { keys.push(key); return values ? `${key}:${values['p1']}` : key; },
    localizedError(message) { return new Error(message()); },
    draw() { draws += 1; },
  });
  return {
    controller, keys, draws: () => draws, proposal: () => proposal, uncertainty: () => uncertainty,
    status: () => status?.(),
  };
}

test('proposal previews validate and retain bounded finite points with lazy localized copy', () => {
  const view = harness();
  const points: Point3[] = [[1, 2, 3], [4, 5, 6]];
  let language = 'en';
  view.controller.setProposalPreview(points, () => language);
  assert.equal(JSON.stringify(view.proposal()), JSON.stringify(points));
  assert.equal(JSON.stringify(view.uncertainty()), '[]');
  assert.equal(view.status(), 'en');
  language = 'cs';
  assert.equal(view.status(), 'cs');
  assert.equal(view.draws(), 1);
  view.controller.setProposalPreview([], 'No proposal');
  assert.equal(view.status(), 'No proposal');
  assert.throws(() => view.controller.setProposalPreview(null), /invalid.proposal.preview/);
  assert.throws(() => view.controller.setProposalPreview(Array.from({ length: 5001 }, () => [0, 0, 0])), /invalid.proposal.preview/);
  assert.throws(() => view.controller.setProposalPreview([[0, Number.NaN, 0]]), /invalid.proposal.points/);
});

test('uncertainty preview copies finite points and rejects malformed or oversized data', () => {
  const view = harness();
  const point: Point3 = [1, 2, 3];
  view.controller.setUncertaintyPreview([point]);
  assert.equal(JSON.stringify(view.uncertainty()), JSON.stringify([point]));
  assert.notEqual(view.uncertainty()[0], point);
  assert.equal(view.draws(), 1);
  assert.throws(() => view.controller.setUncertaintyPreview([[0, Infinity, 1]]), /invalid.uncertain.boundary.points/);
  assert.throws(() => view.controller.setUncertaintyPreview(Array.from({ length: 5001 }, () => [0, 0, 0])), /invalid.uncertain.boundary.points/);
});

test('boundary previews use their dedicated empty and visible status copy', () => {
  const view = harness();
  view.controller.setBoundaryPreview([[0, 0, 0]]);
  assert.match(view.status() || '', /orange.points.show/);
  view.controller.setBoundaryPreview([]);
  assert.match(view.status() || '', /edges.are.unavailable/);
  assert.equal(view.draws(), 2);
});
