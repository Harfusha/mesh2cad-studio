import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";

type Point3 = [number, number, number];
type SvgNode = {
  attributes: Record<string, string>;
  children: SvgNode[];
  classes: Set<string>;
  setAttribute(name: string, value: string): void;
  appendChild(node: SvgNode): SvgNode;
  replaceChildren(): void;
  classList: { add(name: string): void; remove(name: string): void };
};
interface Api { create(dependencies: Record<string, unknown>): { render(): void; set(value: unknown): void } }
interface Context extends vm.Context { Scan2CADViewerProtectedRegions?: Api }

const context = {} as Context;
context["globalThis"] = context;
vm.runInNewContext(readFileSync(path.resolve("web/dist/viewer-protected-regions.js"), "utf8"), context);
const api = context["Scan2CADViewerProtectedRegions"]
  ?? (() => { throw new Error("Viewer protected regions failed to load"); })();

function node(): SvgNode {
  const value: SvgNode = {
    attributes: {}, children: [], classes: new Set<string>(),
    setAttribute(name, content) { value.attributes[name] = content; },
    appendChild(child) { value.children.push(child); return child; },
    replaceChildren() { value.children.length = 0; },
    classList: { add: name => { value.classes.add(name); }, remove: name => { value.classes.delete(name); } },
  };
  return value;
}

function fixture(withProjector = true) {
  const overlay = node();
  let visible = true;
  let hasPoints = true;
  let draws = 0;
  let regions = [{ rings: [[[1, 2, 3], [4, 5, 6]]] as Point3[][] }];
  const controller = api.create({
    overlay,
    getLayerVisible: () => visible,
    hasPoints: () => hasPoints,
    getRegions: () => regions,
    setRegions: (value: typeof regions) => { regions = value; },
    getViewport: () => ({ width: 400, height: 200 }),
    createProjector: () => withProjector
      ? (point: Point3): [number, number, number] => [point[0] + 10, point[1] + 20, point[2] + 30]
      : null,
    project: (point: Point3, width: number, height: number): [number, number, number] => [point[0] + width, point[1] + height, point[2]],
    createElement: () => node(),
    localizedError: (message: () => string) => new Error(message()),
    translate: (key: string) => key,
    draw: () => { draws++; },
  });
  return {
    overlay, controller,
    setVisible(value: boolean) { visible = value; },
    setHasPoints(value: boolean) { hasPoints = value; },
    get regions() { return regions; },
    get draws() { return draws; },
  };
}

test("renders SVG coordinate pairs and reuses the camera projector", () => {
  const state = fixture();
  state.controller.render();
  assert.equal(state.overlay.attributes["viewBox"], "0 0 400 200");
  assert.equal(state.overlay.classes.has("is-visible"), true);
  assert.equal(state.overlay.children[0]?.attributes["points"], "11,22 14,25");
});

test("falls back to point projection and hides without visible scan geometry", () => {
  const state = fixture(false);
  state.setVisible(false);
  state.controller.render();
  assert.equal(state.overlay.classes.has("is-visible"), false);
  assert.equal(state.overlay.children.length, 0);
  state.setVisible(true);
  state.controller.render();
  assert.equal(state.overlay.children[0]?.attributes["points"], "401,202 404,205");
  state.setHasPoints(false);
  state.controller.render();
  assert.equal(state.overlay.classes.has("is-visible"), false);
});

test("loads protected-region renderer before the viewer", () => {
  const html = readFileSync(path.resolve("web/index.html"), "utf8");
  assert.ok(html.indexOf("dist/viewer-protected-regions.js") < html.indexOf("/studio/dist/viewer.js"));
});

test("validates protected-region input, copies centers and builds closed rings", () => {
  const state = fixture();
  const center: Point3 = [1, 2, 3];
  state.controller.set([{ center, radius: 2 }]);
  center[0] = 100;
  const regions = JSON.parse(JSON.stringify(state.regions)) as { rings: Point3[][] }[];
  assert.equal(regions.length, 1);
  assert.deepEqual(regions[0]?.rings.map(ring => ring.length), [49, 49, 49]);
  assert.deepEqual(regions[0]?.rings[0]?.[0], [3, 2, 3]);
  assert.equal(state.draws, 1);
  assert.throws(() => state.controller.set([{ center: [0, 0, 0], radius: 0 }]), /viewer\.setProtectedRegions\.invalid\.protected\.regions/);
  assert.throws(() => state.controller.set([null]), /viewer\.setProtectedRegions\.invalid\.protected\.regions/);
  assert.equal(state.draws, 1);
});
