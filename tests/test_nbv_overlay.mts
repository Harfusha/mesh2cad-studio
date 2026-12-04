import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";

type Point3 = [number, number, number];
interface ArrowGeometry { shaft: [Point3, Point3]; head: [Point3[], Point3[], Point3[]]; target: Point3 }
interface NbvApi {
  computeNbvArrowGeometry(data: unknown): ArrowGeometry;
  buildNbvLineSegments(data: unknown): number[];
  formatNbvGuidance(data: unknown): string;
  uncertaintyToRgb(value: unknown): [number, number, number];
  renderNbvInViewer(viewer: unknown, data: unknown): boolean;
  clearNbvInViewer(viewer: unknown): boolean;
}

const translations: Record<string, string> = {
  "nbv.overlay.computeNbvArrowGeometry.invalid.next.view.data": "Údaje doporučeného pohledu nejsou platné",
  "nbv.overlay.computeNbvArrowGeometry.invalid.next.view.data.coordinates.must.be.finite": "Pozice a cíl musí obsahovat konečná 3D čísla",
  "nbv.overlay.computeNbvArrowGeometry.the.view.direction.is.too.short": "Příliš krátký vektor pohledu",
  "nbv.guidance.noGain": "No useful additional view",
  "nbv.guidance.flip": "Otočte díl",
  "nbv.guidance.capture": "Capture view",
  "nbv.overlay.formatNbvGuidance.suggested.view.azimuth.elevation": "Doporučený pohled: azimut {p1}°, výška {p2}° — {p3}",
};
const i18n = {
  t(key: string, values: Record<string, string | number> = {}): string {
    return Object.entries(values).reduce((text, [name, value]) => text.replaceAll(`{${name}}`, String(value)), translations[key] ?? key);
  },
  localizedError(message: () => string): Error { return new Error(message()); },
};
const context = { Scan2CADI18n: i18n } as vm.Context & { Scan2CADNbvOverlay?: NbvApi };
context["globalThis"] = context;
context["window"] = context;
vm.runInNewContext(readFileSync(path.resolve("web/dist/nbv-overlay.js"), "utf8"), context);
const nbv = context.Scan2CADNbvOverlay;
assert.ok(nbv);
const normalize = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

test("computes finite shaft and arrowhead geometry", () => {
  const geometry = nbv.computeNbvArrowGeometry({ position: [0, 0, 300], look_at: [0, 0, 0] });
  assert.deepEqual(normalize(geometry.shaft[0]), [0, 0, 300]);
  assert.equal(geometry.head.length, 3);
  assert.deepEqual(normalize(geometry.target), [0, 0, 0]);
  assert.equal(nbv.buildNbvLineSegments({ position: [0, 0, 100], look_at: [0, 0, 0] }).length, 24);
});

test("rejects malformed, non-finite, and near-zero view vectors", () => {
  assert.throws(() => nbv.computeNbvArrowGeometry({}), /Údaje doporučeného pohledu/);
  assert.throws(() => nbv.computeNbvArrowGeometry({ position: [0, Number.NaN, 1], look_at: [0, 0, 0] }), /konečná 3D čísla/);
  assert.throws(() => nbv.computeNbvArrowGeometry({ position: [0, 0], look_at: [0, 0, 0] }), /konečná 3D čísla/);
  assert.throws(() => nbv.computeNbvArrowGeometry({ position: [0, 0, 0], look_at: [0, 0, 0] }), /Příliš krátký/);
});

test("formats guidance from numeric metadata without exposing supplied prose", () => {
  const message = nbv.formatNbvGuidance({ azimuth_deg: 45.2, elevation_deg: 30.1, recommends_flip: true, hud_guidance_text: "raw" });
  assert.match(message, /azimut 45°/);
  assert.match(message, /výška 30°/);
  assert.match(message, /Otočte díl/);
  assert.doesNotMatch(message, /raw/);
  assert.match(nbv.formatNbvGuidance({ expected_gain: 0 }), /No useful additional view/);
});

test("maps uncertainty to bounded RGB and neutral gray when unknown", () => {
  assert.deepEqual(normalize(nbv.uncertaintyToRgb(0)), [0, 255, 0]);
  assert.deepEqual(normalize(nbv.uncertaintyToRgb(1)), [255, 0, 0]);
  assert.deepEqual(normalize(nbv.uncertaintyToRgb(0.5)), [255, 255, 0]);
  assert.deepEqual(normalize(nbv.uncertaintyToRgb(Number.NaN)), [128, 128, 128]);
  assert.deepEqual(normalize(nbv.uncertaintyToRgb(undefined)), [128, 128, 128]);
  assert.deepEqual(normalize(nbv.uncertaintyToRgb(-2)), [0, 255, 0]);
  assert.deepEqual(normalize(nbv.uncertaintyToRgb(3)), [255, 0, 0]);
});

test("connects viewer capabilities and safely falls back to wireframe", () => {
  let cleared = false;
  const lineSpec: ({ type: string; params: { segments: number[] } } | null)[] = [null];
  const viewer = {
    setGhostWireframe(spec: { type: string; params: { segments: number[] } }) { lineSpec[0] = spec; },
    clearGhostWireframe() { cleared = true; lineSpec[0] = null; },
  };
  assert.equal(nbv.renderNbvInViewer(viewer, { position: [10, 20, 30], look_at: [0, 0, 0] }), true);
  assert.equal(lineSpec[0]?.type, "lines");
  assert.equal(nbv.clearNbvInViewer(viewer), true);
  assert.equal(cleared, true);
  assert.equal(lineSpec[0], null);
  assert.equal(nbv.renderNbvInViewer({}, {}), false);
  assert.equal(nbv.clearNbvInViewer(null), false);
});
