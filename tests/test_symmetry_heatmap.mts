import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";

type Mode = "MIRROR_PLANE" | "MIRROR_CROSS" | "ROTATIONAL_AXIS";
interface HeatmapResult {
  mode: Mode;
  deviationMm: (number | null)[];
  measuredCount: number;
  unknownCount: number;
  legend: { unit: "mm"; minMm: number | null; maxMm: number | null };
}
interface SymmetryHeatmapApi {
  buildSymmetryHeatmap(points: unknown, options: unknown): HeatmapResult;
}

const context = { console } as vm.Context & { Scan2CADSymmetryHeatmap?: SymmetryHeatmapApi };
context["globalThis"] = context;
context["window"] = context;
vm.runInNewContext(readFileSync("web/dist/symmetry-heatmap.js", "utf8"), context);
const api = context["Scan2CADSymmetryHeatmap"];
assert.ok(api);
const calibrated = { scaleMmPerUnit: 2, samplingResolutionMm: 0.1 };
const normalize = <T,>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

test("mirror plane compares only observed reflected partners in millimeters", () => {
  const result = api.buildSymmetryHeatmap([[1.05, 0, 0], [-1, 0, 0]], {
    ...calibrated,
    mode: "MIRROR_PLANE",
    plane: { point: [0, 0, 0], normal: [1, 0, 0] },
  });
  assert.deepEqual(normalize(result.deviationMm), [0.1, 0.1]);
  assert.equal(result.legend.unit, "mm");
  assert.equal(result.measuredCount, 2);
});

test("missing reflected coverage stays unknown", () => {
  const result = api.buildSymmetryHeatmap([[1, 0, 0]], {
    ...calibrated,
    mode: "MIRROR_PLANE",
    plane: { point: [0, 0, 0], normal: [1, 0, 0] },
  });
  assert.deepEqual(normalize(result.deviationMm), [null]);
  assert.equal(result.unknownCount, 1);
});

test("mirror cross compares both perpendicular planes across four quadrants", () => {
  const result = api.buildSymmetryHeatmap([[1, 1, 0], [-1, 1, 0], [1, -1, 0], [-1, -1, 0]], {
    ...calibrated,
    mode: "MIRROR_CROSS",
    cross: { origin: [0, 0, 0], normals: [[1, 0, 0], [0, 1, 0]] },
  });
  assert.deepEqual(normalize(result.deviationMm), [0, 0, 0, 0]);
  assert.equal(result.measuredCount, 4);
});

test("rotational profile compares all four measured sectors around a confirmed axis", () => {
  const result = api.buildSymmetryHeatmap([[1, 0, 0], [0, 1, 0], [-1, 0, 0], [0, -1, 0]], {
    ...calibrated,
    mode: "ROTATIONAL_AXIS",
    axis: { origin: [0, 0, 0], direction: [0, 0, 1] },
  });
  assert.deepEqual(normalize(result.deviationMm), [0, 0, 0, 0]);
});

test("excluded asymmetry remains unknown on both sides of a comparison", () => {
  const result = api.buildSymmetryHeatmap([[1, 0, 0], [-1, 0, 0]], {
    ...calibrated,
    mode: "MIRROR_PLANE",
    plane: { point: [0, 0, 0], normal: [1, 0, 0] },
    exclusions: [{ center: [1, 0, 0], radius: 0.1 }],
  });
  assert.deepEqual(normalize(result.deviationMm), [null, null]);
});

test("uncalibrated or oversized viewer inputs fail closed", () => {
  assert.throws(() => api.buildSymmetryHeatmap([[1, 0, 0]], {
    mode: "MIRROR_PLANE",
    plane: { point: [0, 0, 0], normal: [1, 0, 0] },
    samplingResolutionMm: 0.1,
  }), /CALIBRATION_REQUIRED/);
  assert.throws(() => api.buildSymmetryHeatmap(Array.from({ length: 5001 }, () => [0, 0, 0]), {
    ...calibrated,
    mode: "MIRROR_PLANE",
    plane: { point: [0, 0, 0], normal: [1, 0, 0] },
  }), /TOO_MANY_POINTS/);
});

test("malformed points, exclusions and modes report contract failures", () => {
  assert.throws(() => api.buildSymmetryHeatmap([[0, Number.NaN, 0]], calibrated), /INVALID_POINTS/);
  assert.throws(() => api.buildSymmetryHeatmap([[0, 0, 0]], { ...calibrated, exclusions: [{ center: [0, 0, 0], radius: 0 }] }), /INVALID_EXCLUSIONS/);
  assert.throws(() => api.buildSymmetryHeatmap([[0, 0, 0]], { ...calibrated, mode: "UNKNOWN" }), /INVALID_MODE/);
});
