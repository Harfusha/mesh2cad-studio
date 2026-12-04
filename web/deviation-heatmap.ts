(() => {
type Point3 = [number, number, number];
type HeatmapGroups = [Point3[], Point3[], Point3[], Point3[], Point3[]];

interface RawDeviationEntry {
  point: Point3;
  devMm: number;
  normalized: number;
}

interface DeviationHeatmapData {
  points: Point3[];
  groups: HeatmapGroups;
  totalCount: number;
  maxDeviationMm: number;
  rawEntries: RawDeviationEntry[];
  activeToleranceMm?: number;
}

const MAX_BYTES = 100_000_000;
const MAX_POINTS = 5_000;
const HEADER_END = 'end_header';

function fail(code: 'SIZE' | 'FORMAT' | 'HEADER' | 'VERTEX'): never {
  throw new Error(`DEVIATION_HEATMAP_${code}`);
}

function emptyGroups(): HeatmapGroups {
  return [[], [], [], [], []];
}

function parseDeviationPly(input: Uint8Array): DeviationHeatmapData {
  if (input.byteLength > MAX_BYTES) fail('SIZE');

  const text = new TextDecoder('utf-8', { fatal: true }).decode(input);
  if (!/^ply\r?\nformat ascii 1\.0/m.test(text.slice(0, 256))) fail('FORMAT');

  const headerEnd = text.indexOf(HEADER_END);
  if (headerEnd < 0) fail('HEADER');
  const header = text.slice(0, headerEnd).split(/\r?\n/);
  if (!header.includes('format ascii 1.0')) fail('FORMAT');

  const vertexLines = header.filter((line) => /^element vertex \d+$/.test(line));
  const vertexLine = vertexLines[0];
  const properties = header.filter((line) => line.startsWith('property '));
  const expectedProperties = [
    'property float x',
    'property float y',
    'property float z',
    'property uchar red',
    'property uchar green',
    'property uchar blue',
  ];
  const count = vertexLine === undefined ? Number.NaN : Number(vertexLine.split(' ')[2]);
  if (
    !Number.isSafeInteger(count)
    || count < 1
    || vertexLines.length !== 1
    || properties.join('|') !== expectedProperties.join('|')
  ) {
    fail('VERTEX');
  }

  let cursor = headerEnd + HEADER_END.length;
  if (text.startsWith('\r\n', cursor)) cursor += 2;
  else if (text.startsWith('\n', cursor)) cursor += 1;

  const sampleCount = Math.min(count, MAX_POINTS);
  const points: Point3[] = [];
  const groups = emptyGroups();
  const rawEntries: RawDeviationEntry[] = [];
  let sample = 0;
  let target = 0;

  for (let index = 0; index < count; index += 1) {
    const lineEnd = text.indexOf('\n', cursor);
    const stop = lineEnd < 0 ? text.length : lineEnd;
    if (cursor >= text.length) fail('VERTEX');

    if (index === target) {
      const values = text.slice(cursor, stop).trim().split(/\s+/).map(Number);
      const x = values[0];
      const y = values[1];
      const z = values[2];
      const redValue = values[3];
      const greenValue = values[4];
      const blueValue = values[5];
      if (
        values.length < 6
        || x === undefined || y === undefined || z === undefined
        || redValue === undefined || greenValue === undefined || blueValue === undefined
        || ![x, y, z, redValue, greenValue, blueValue].every(Number.isFinite)
        || [redValue, greenValue, blueValue].some((value) => value < 0 || value > 255 || !Number.isInteger(value))
      ) {
        fail('VERTEX');
      }

      const point: Point3 = [x, y, z];
      const red = redValue / 255;
      const blue = blueValue / 255;
      // shortcut: colors encode approximate 0..0.2 mm bins; use scalar PLY deviations once the exporter adds them.
      const normalized = red >= 0.999 ? 1 : red > 0 ? (red + 0.5) / 2 : Math.max(0, (0.5 - blue) / 2);
      const devMm = (normalized - 0.5) * 0.4;
      const bin = Math.min(4, Math.floor(normalized * 5));
      const group = groups[bin];
      if (group === undefined) fail('VERTEX');

      points.push(point);
      group.push(point);
      rawEntries.push({ point, devMm, normalized });
      sample += 1;
      target = Math.floor((sample * count) / sampleCount);
    }

    cursor = stop + 1;
  }

  return { points, groups, totalCount: count, maxDeviationMm: 0.2, rawEntries };
}

function rebinDeviation(
  heatmap: DeviationHeatmapData | null | undefined,
  toleranceMm: number,
): DeviationHeatmapData | null | undefined {
  if (heatmap === null || heatmap === undefined || !Array.isArray(heatmap.rawEntries)) return heatmap;

  const tolerance = Math.max(0.001, Number(toleranceMm) || 0.05);
  const groups = emptyGroups();
  for (const { point, devMm } of heatmap.rawEntries) {
    let bin = 2;
    if (devMm < -tolerance * 1.5) bin = 0;
    else if (devMm < -tolerance * 0.5) bin = 1;
    else if (devMm > tolerance * 1.5) bin = 4;
    else if (devMm > tolerance * 0.5) bin = 3;
    const group = groups[bin];
    if (group === undefined) fail('VERTEX');
    group.push(point);
  }
  return { ...heatmap, groups, activeToleranceMm: tolerance };
}

function packHeatmapPoints(group: unknown): Float32Array {
  if (!Array.isArray(group)) throw new TypeError('Heatmap points must be an array');
  const points: unknown[] = group;
  const values = new Float32Array(points.length * 3);
  for (let index = 0; index < points.length; index += 1) {
    const point: unknown = points[index];
    if (!(index in points) || !Array.isArray(point) || point.length !== 3
      || !(0 in point) || !(1 in point) || !(2 in point)) {
      return new Float32Array(points.flat() as number[]);
    }
    const coordinates = point as number[];
    const offset = index * 3;
    values[offset] = coordinates[0] as number;
    values[offset + 1] = coordinates[1] as number;
    values[offset + 2] = coordinates[2] as number;
  }
  return values;
}

const api = { parseDeviationPly, rebinDeviation, packHeatmapPoints };
if (typeof window !== 'undefined') window.Scan2CADDeviationHeatmap = api;
})();
