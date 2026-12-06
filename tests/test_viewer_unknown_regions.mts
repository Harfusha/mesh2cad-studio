import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";

type Point3 = [number, number, number];
type Segment3 = [Point3, Point3];
interface UnknownRegionGeometryApi {
  boxEdges(region: unknown): Segment3[];
  candidateUnknownRegions(document: unknown): unknown[];
  candidateObservedOpenBoundaries(document: unknown): unknown[];
}
interface MessageCatalog { en: Record<string, string>; cs: Record<string, string> }

const i18n = {
  t: (key: string): string => key === "viewer.setUnknownRegions.invalid.unknown.region"
    ? "Obrys této neznámé oblasti není platný"
    : key,
  localizedError: (message: () => string): Error => new Error(message()),
};
const context = { Scan2CADI18n: i18n } as vm.Context & { Scan2CADUnknownRegionGeometry?: UnknownRegionGeometryApi };
context["globalThis"] = context;
context["window"] = context;
vm.runInNewContext(readFileSync(path.resolve("web/dist/unknown-region-geometry.js"), "utf8"), context);
const geometry = context["Scan2CADUnknownRegionGeometry"];
assert.ok(geometry);
const normalize = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

test("unknown bounds become twelve edges without inventing surface points", () => {
  const region = { min: [1, 2, 3], max: [4, 6, 8], reason: "OCCLUDED" };
  const edges = normalize(geometry.boxEdges(region));
  assert.equal(edges.length, 12);
  assert.ok(edges.every(([start, end]) => start.length === 3 && end.length === 3));
  assert.ok(edges.flat().every(point => point.every((coordinate, axis) =>
    coordinate === region.min[axis] || coordinate === region.max[axis])));
  assert.deepEqual(region, { min: [1, 2, 3], max: [4, 6, 8], reason: "OCCLUDED" });
});

test("unknown bounds reject malformed and inverted ranges", () => {
  assert.throws(() => geometry.boxEdges({ min: [0, 0], max: [1, 1, 1] }), /Obrys této neznámé oblasti/);
  assert.throws(() => geometry.boxEdges({ min: [2, 0, 0], max: [1, 1, 1] }), /Obrys této neznámé oblasti/);
  assert.throws(() => geometry.boxEdges(null), /Obrys této neznámé oblasti/);
});

test("candidate unknown regions prefer lineage and fall back to validation", () => {
  const regions = [{ min: [0, 0, 0], max: [1, 1, 1], reason: "REMOVED_OR_OCCLUDED_SURFACE_UNKNOWN" }];
  assert.equal(geometry.candidateUnknownRegions({ lineage: { unknown_regions: regions }, validation: { unknown_regions: [] } }), regions);
  assert.deepEqual(geometry.candidateUnknownRegions({ validation: { unknown_regions: regions } }), regions);
  assert.deepEqual(normalize(geometry.candidateUnknownRegions({})), []);
  assert.deepEqual(normalize(geometry.candidateUnknownRegions(null)), []);
});

test("observed open boundaries prefer lineage and fall back to validation", () => {
  const boundaries = [{ min: [0, 0, 0], max: [1, 2, 0], edge_count: 14 }];
  assert.equal(geometry.candidateObservedOpenBoundaries({
    lineage: { observed_open_boundaries: boundaries }, validation: { observed_open_boundaries: [] },
  }), boundaries);
  assert.deepEqual(geometry.candidateObservedOpenBoundaries({ validation: { observed_open_boundaries: boundaries } }), boundaries);
  assert.deepEqual(normalize(geometry.candidateObservedOpenBoundaries({})), []);
});

test("compiled geometry loads before viewer and UI exposes its layer", () => {
  const html = readFileSync("web/index.html", "utf8");
  const viewer = readFileSync("web/viewer.ts", "utf8");
  const fitHelper = readFileSync("web/viewer-fit.ts", "utf8");
  const app = readFileSync("web/app.js", "utf8");
  const candidateResult = readFileSync("web/app/candidate-result.mts", "utf8");
  const geometryScript = html.indexOf("dist/unknown-region-geometry.js");
  const evidenceScript = html.indexOf("dist/viewer-evidence.js");
  const fitScript = html.indexOf("dist/viewer-fit.js");
  const symmetryControllerScript = html.indexOf("dist/viewer-symmetry-controller.js");
  const deviationControllerScript = html.indexOf("dist/viewer-deviation-controller.js");
  const ghostScript = html.indexOf("dist/ghost-wireframe.js");
  const fixtureComparisonScript = html.indexOf("dist/viewer-fixture-comparison.js");
  const viewerScript = html.indexOf("/studio/dist/viewer.js");
  assert.ok(geometryScript >= 0 && evidenceScript > geometryScript && fitScript > evidenceScript
    && symmetryControllerScript > fitScript && deviationControllerScript > symmetryControllerScript
    && ghostScript > deviationControllerScript && fixtureComparisonScript > ghostScript
    && viewerScript > fixtureComparisonScript);
  assert.match(html, /data-view-layer="unknown"/);
  assert.match(html, /scan-unknown-regions/);
  assert.match(viewer, /setUnknownRegions\(regions\)/);
  assert.match(viewer, /renderUnknownRegions\(\)/);
  assert.match(viewer, /Scan2CADViewerFit\.fitVisibleGeometryZoom/);
  assert.match(fitHelper, /layerVisibility\.unknown/);
  assert.match(fitHelper, /boxEdges\(region\)/);
  assert.match(viewer, /setObservedOpenBoundaries\(regions\)/);
  const require = createRequire(import.meta.url);
  const messages = require("../web/dist/app/locales/messages.js") as MessageCatalog;
  assert.ok(Object.values(messages.cs).some(value => value.includes("Pozorovaný okraj skenu")));
  assert.equal((app.match(/candidateUnknownRegions\(doc\)/g) ?? []).length, 1);
  assert.equal((app.match(/candidateObservedOpenBoundaries\(doc\)/g) ?? []).length, 1);
  assert.equal((candidateResult.match(/candidateUnknownRegions\(candidate\)/g) ?? []).length, 2);
  assert.equal((candidateResult.match(/candidateObservedOpenBoundaries\(candidate\)/g) ?? []).length, 2);
  assert.match(app, /setUnknownRegions\(result\.unknown_regions/);
  assert.match(app, /createCandidateResultController/);
  assert.match(candidateResult, /deps\.setUnknownRegions\(deps\.candidateUnknownRegions\(candidate\)\)/);
  assert.match(candidateResult, /deps\.setObservedOpenBoundaries\(deps\.candidateObservedOpenBoundaries\(candidate\)\)/);
});
