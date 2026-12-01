// CPU-only benchmark of the actual viewer's WebGL heatmap buffer packing.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('web/viewer.js', 'utf8');
const start = source.indexOf(' function packHeatmapPoints(group){');
const end = source.indexOf(' function draw(){', start);
if (start < 0 || end < 0) throw Error('Heatmap helper missing');
const candidate = vm.runInThisContext(`(${source.slice(start, end).trim()})`);
const baseline = points => new Float32Array(points.flat());
const group = Array.from({length: 5000}, (_, i) => [i * 0.1, -i, Math.sin(i)]);
for (const fixture of [group, [[4, , 6]], [[], [1, 2, 3]], []]) {
  assert.deepEqual(Array.from(candidate(fixture)), Array.from(baseline(fixture)));
}
for (let i = 0; i < 30; i++) { baseline(group); candidate(group); }
const samples = {baseline: [], candidate: []};
for (let iteration = 0; iteration < 11; iteration++) {
  const variants = [['baseline', baseline], ['candidate', candidate]];
  for (const [name, run] of iteration % 2 ? variants.reverse() : variants) {
    const startTime = performance.now();
    for (let i = 0; i < 40; i++) assert.equal(run(group).length, 15000);
    samples[name].push((performance.now() - startTime) / 40);
  }
}
const median = values => [...values].sort((a, b) => a - b)[Math.floor(values.length / 2)];
console.log(JSON.stringify({points: group.length, exact_parity: true, samples_ms: samples,
  median_ms: {baseline: median(samples.baseline), candidate: median(samples.candidate)}}));
