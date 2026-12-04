import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';

type SvgNode = {
  attributes: Record<string, string>;
  children: SvgNode[];
  classes: Set<string>;
  hidden: boolean;
  textContent: string;
  setAttribute(name: string, value: string): void;
  appendChild(node: SvgNode): SvgNode;
  replaceChildren(): void;
  classList: { add(name: string): void; remove(name: string): void };
};
type Controller = { render(): void };
type Api = { create(dependencies: Record<string, unknown>): Controller };
interface Context extends vm.Context { Scan2CADViewerUnknownRegions?: Api }

function node(): SvgNode {
  const value: SvgNode = {
    attributes: {}, children: [], classes: new Set<string>(), hidden: true, textContent: '',
    setAttribute(name, content) { value.attributes[name] = content; },
    appendChild(child) { value.children.push(child); return child; },
    replaceChildren() { value.children.length = 0; },
    classList: { add: name => { value.classes.add(name); }, remove: name => { value.classes.delete(name); } },
  };
  return value;
}

const context = {} as Context;
context['globalThis'] = context;
vm.runInNewContext(readFileSync(path.resolve('web/dist/viewer-unknown-regions.js'), 'utf8'), context);
const api = context['Scan2CADViewerUnknownRegions']
  ?? (() => { throw new Error('Viewer unknown-region overlay failed to load'); })();

test('renders unknown and observed boundaries with localized evidence and visibility state', () => {
  const overlay = node();
  const coverageDetails = node();
  const coverageCounts = node();
  const coverageNote = node();
  const labels: string[] = [];
  let layerVisible = true;
  const evidence = {
    observed_regions: [{ point_count: 5, triangle_count: 2 }],
    inferred_regions: [{}], unknown_regions: [{}, {}], completed_regions: [{}, {}, {}],
  };
  const controller = api.create({
    overlay, coverageDetails, coverageCounts, coverageNote,
    getLayerVisible: () => layerVisible,
    getUnknownRegionCount: () => 1,
    getUnknownRegions: () => [{ id: 'unknown' }],
    getObservedOpenBoundaries: () => [{ min: [0, 0, 0], max: [1, 1, 1], edge_count: 7 }],
    getEvidence: () => evidence,
    hasGeometry: () => true,
    getViewport: () => ({ width: 500, height: 250 }),
    boxEdges: () => [[[1, 2, 3], [4, 5, 6]]],
    project: (point: [number, number, number]) => [point[0] + 1, point[1] + 2, 1],
    createElement: () => node(),
    bindText: (element: SvgNode, message: string | (() => string)) => {
      const label = typeof message === 'function' ? message() : message;
      element.textContent = label;
      labels.push(label);
    },
    translate: (key: string) => key,
  });

  controller.render();
  assert.equal(overlay.attributes['viewBox'], '0 0 500 250');
  assert.equal(overlay.classes.has('is-visible'), true);
  assert.equal(coverageDetails.hidden, false);
  assert.equal(coverageCounts.hidden, false);
  assert.equal(coverageNote.textContent, 'viewer.renderUnknownRegions.edges.mark.the.end.of.the.observed.scan');
  assert.equal(overlay.children.length, 2);
  assert.equal(overlay.children[0]?.children[1]?.attributes['x1'], '2');
  assert.equal(overlay.children[1]?.children[1]?.attributes['stroke-dasharray'], '4 3');
  assert.ok(labels.includes('viewer.renderUnknownRegions.observed.scan.boundary.edges.the.surface.beyond.the'));

  layerVisible = false;
  controller.render();
  assert.equal(overlay.children.length, 0);
  assert.equal(overlay.classes.has('is-visible'), false);
  assert.equal(coverageDetails.hidden, true);
});

test('loads the unknown-region renderer before the viewer', () => {
  const html = readFileSync(path.resolve('web/index.html'), 'utf8');
  assert.ok(html.indexOf('dist/viewer-unknown-regions.js') < html.indexOf('/studio/dist/viewer.js'));
});
