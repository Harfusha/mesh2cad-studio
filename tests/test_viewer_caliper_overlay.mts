import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";

type Point3 = [number, number, number];
type Measurement = { p1: Point3; p2: Point3; distance: number };
type SvgNode = {
  attributes: Record<string, string>;
  children: SvgNode[];
  classes: Set<string>;
  text: string;
  setAttribute(name: string, value: string): void;
  appendChild(node: SvgNode): SvgNode;
  replaceChildren(): void;
  classList: { add(name: string): void; remove(name: string): void };
};
interface Api { create(dependencies: Record<string, unknown>): { render(): void } }
interface Context extends vm.Context { Scan2CADViewerCaliperOverlay?: Api }

const context = {} as Context;
context["globalThis"] = context;
vm.runInNewContext(readFileSync(path.resolve("web/dist/viewer-caliper-overlay.js"), "utf8"), context);
const api = context["Scan2CADViewerCaliperOverlay"]
  ?? (() => { throw new Error("Viewer caliper overlay failed to load"); })();

function node(): SvgNode {
  const value: SvgNode = {
    attributes: {}, children: [], classes: new Set<string>(), text: "",
    setAttribute(name, content) { value.attributes[name] = content; },
    appendChild(child) { value.children.push(child); return child; },
    replaceChildren() { value.children.length = 0; },
    classList: { add: name => { value.classes.add(name); }, remove: name => { value.classes.delete(name); } },
  };
  return value;
}

function fixture() {
  const overlay = node();
  let active = true;
  let points: { point: Point3 }[] = [];
  let measurement: Measurement | null = null;
  const controller = api.create({
    overlay,
    getViewport: () => ({ width: 400, height: 200 }),
    isActive: () => active,
    getPoints: () => points,
    getMeasurement: () => measurement,
    project: (point: Point3, width: number, height: number): [number, number] => [point[0] + width, point[1] + height],
    createElement: () => node(),
    bindText: (element: SvgNode, render: () => string) => { element.text = render(); },
    translate: (key: string) => key,
  });
  return {
    overlay, controller,
    setPoints(value: { point: Point3 }[]) { points = value; },
    setMeasurement(value: Measurement | null) { measurement = value; },
    setActive(value: boolean) { active = value; },
  };
}

test("renders one picked point with localized label", () => {
  const state = fixture();
  state.setPoints([{ point: [1, 2, 0] }]);
  state.controller.render();
  assert.equal(state.overlay.attributes["viewBox"], "0 0 400 200");
  assert.equal(state.overlay.classes.has("is-visible"), true);
  assert.deepEqual(state.overlay.children.map(child => child.attributes["r"] ?? child.text), ["8", "4", "copy.point.1"]);
  assert.equal(state.overlay.children[0]?.attributes["cx"], "401");
});

test("renders completed measurement and hides empty inactive overlay", () => {
  const state = fixture();
  state.setActive(false);
  state.setMeasurement({ p1: [1, 2, 0], p2: [5, 6, 0], distance: 5.678 });
  state.controller.render();
  assert.equal(state.overlay.classes.has("is-visible"), true);
  assert.equal(state.overlay.children.length, 5);
  assert.equal(state.overlay.children[0]?.attributes["x1"], "401");
  assert.equal(state.overlay.children[4]?.text, "5.68 mm");
  state.setMeasurement(null);
  state.controller.render();
  assert.equal(state.overlay.classes.has("is-visible"), false);
  assert.equal(state.overlay.children.length, 0);
});

test("loads caliper renderer before the viewer", () => {
  const html = readFileSync(path.resolve("web/index.html"), "utf8");
  assert.ok(html.indexOf("dist/viewer-caliper-overlay.js") < html.indexOf("/studio/dist/viewer.js"));
});
