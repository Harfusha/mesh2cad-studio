import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";

type PointGroup = readonly (number | undefined)[];
type PointGroups = readonly PointGroup[];
type PackPoints = (points: unknown) => Float32Array;
type Variant = readonly ["baseline" | "candidate" | "typed-array-set", PackPoints];

const benchmarkWindow = {} as Window;
Object.assign(globalThis, { window: benchmarkWindow });
vm.runInThisContext(readFileSync("web/dist/deviation-heatmap.js", "utf8"));
const candidateUnknown: unknown = benchmarkWindow.Scan2CADDeviationHeatmap?.packHeatmapPoints;
assert.equal(typeof candidateUnknown, "function", "Compiled heatmap helper must be available");
const candidate = candidateUnknown as PackPoints;
const baseline: PackPoints = input => new Float32Array((input as PointGroups).flat().map(value => value as number));
const typedArraySet: PackPoints = input => {
  if (!Array.isArray(input)) throw new TypeError("Heatmap points must be an array");
  const points: unknown[] = input;
  const values = new Float32Array(points.length * 3);
  for (let index = 0; index < points.length; index += 1) {
    const point: unknown = points[index];
    if (!(index in points) || !Array.isArray(point) || point.length !== 3
      || !(0 in point) || !(1 in point) || !(2 in point)) {
      return new Float32Array(points.flat() as number[]);
    }
    values.set(point as number[], index * 3);
  }
  return values;
};
const group: PointGroup[] = Array.from({ length: 5_000 }, (_, index) => [index * 0.1, -index, Math.sin(index)]);
const fixtures: PointGroups[] = [group, [[4, , 6]], [[], [1, 2, 3]], []];

for (const fixture of fixtures) {
  assert.deepEqual(Array.from(candidate(fixture)), Array.from(baseline(fixture)));
  assert.deepEqual(Array.from(typedArraySet(fixture)), Array.from(candidate(fixture)));
}

for (let index = 0; index < 30; index++) {
  baseline(group);
  candidate(group);
  typedArraySet(group);
}

const samples: Record<Variant[0], number[]> = { baseline: [], candidate: [], "typed-array-set": [] };
for (let iteration = 0; iteration < 11; iteration++) {
  const variants: Variant[] = [
    ["baseline", baseline],
    ["candidate", candidate],
    ["typed-array-set", typedArraySet],
  ];
  const start = iteration % variants.length;
  const ordered = [...variants.slice(start), ...variants.slice(0, start)];
  for (const [name, run] of ordered) {
    const startTime = performance.now();
    for (let index = 0; index < 40; index++) assert.equal(run(group).length, 15_000);
    samples[name].push((performance.now() - startTime) / 40);
  }
}

function median(values: readonly number[]): number {
  const sorted = [...values].sort((left, right) => left - right);
  return sorted[Math.floor(sorted.length / 2)]!;
}

console.log(JSON.stringify({
  points: group.length,
  exact_parity: true,
  samples_ms: samples,
  median_ms: {
    baseline: median(samples.baseline),
    candidate: median(samples.candidate),
    "typed-array-set": median(samples["typed-array-set"]),
  },
}));
