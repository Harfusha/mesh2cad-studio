import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";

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
interface Context extends vm.Context { Scan2CADViewerTriadOverlay?: Api }

const context = {} as Context;
context["globalThis"] = context;
vm.runInNewContext(readFileSync(path.resolve("web/dist/viewer-triad-overlay.js"), "utf8"), context);
const api = context["Scan2CADViewerTriadOverlay"]
  ?? (() => { throw new Error("Viewer triad overlay failed to load"); })();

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
  let yaw = 0;
  let pitch = 0;
  let width = 400;
  let height = 200;
  const controller = api.create({
    overlay,
    getViewport: () => ({ width, height }),
    getOrientation: () => ({ yaw, pitch }),
    createElement: () => node(),
    bindText: (element: SvgNode, render: () => string) => { element.text = render(); },
  });
  return {
    overlay, controller,
    setOrientation(nextYaw: number, nextPitch: number) { yaw = nextYaw; pitch = nextPitch; },
    setViewport(nextWidth: number, nextHeight: number) { width = nextWidth; height = nextHeight; },
  };
}

test("renders coordinate axes around the viewport triad origin", () => {
  const state = fixture();
  state.controller.render();
  assert.equal(state.overlay.attributes["viewBox"], "0 0 400 200");
  assert.equal(state.overlay.classes.has("is-visible"), true);
  assert.equal(state.overlay.children.length, 10);
  assert.deepEqual(state.overlay.children.slice(1).filter((_, index) => index % 3 === 2).map(item => item.text), ["X", "Y", "Z"]);
  assert.equal(state.overlay.children[1]?.attributes["x2"], "73");
  assert.equal(state.overlay.children[4]?.attributes["y2"], "127");
});

test("sorts axes by camera depth and uses fallback viewport dimensions", () => {
  const state = fixture();
  state.setOrientation(Math.PI / 2, 0);
  state.setViewport(0, 0);
  state.controller.render();
  assert.equal(state.overlay.attributes["viewBox"], "0 0 960 330");
  assert.deepEqual(state.overlay.children.slice(1).filter((_, index) => index % 3 === 2).map(item => item.text), ["Y", "Z", "X"]);
});

test("loads triad renderer before the viewer", () => {
  const html = readFileSync(path.resolve("web/index.html"), "utf8");
  assert.ok(html.indexOf("dist/viewer-triad-overlay.js") < html.indexOf("/studio/dist/viewer.js"));
});
