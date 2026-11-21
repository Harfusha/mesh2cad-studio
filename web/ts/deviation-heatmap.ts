export interface RawDeviationEntry {
  point: [number, number, number];
  devMm: number;
  normalized: number;
}

export interface DeviationHeatmapData {
  points: [number, number, number][];
  colors: string[];
  groups: [number, number, number][][];
  totalCount: number;
  maxDeviationMm: number;
  rawEntries: RawDeviationEntry[];
  units: string;
}

const HEATMAP_COLORS: string[] = ['#3b82f6', '#06b6d4', '#10b981', '#f59e0b', '#ef4444'];

export function rebinDeviation(heatmap: DeviationHeatmapData, toleranceMm: number): DeviationHeatmapData {
  if (!heatmap?.rawEntries?.length) return heatmap;
  const tol = Math.max(0.001, Number(toleranceMm) || 0.05);
  const groups: [number, number, number][][] = [[], [], [], [], []];

  for (const entry of heatmap.rawEntries) {
    const dev = entry.devMm;
    const pt = entry.point;
    if (Math.abs(dev) <= tol) {
      groups[2].push(pt);
    } else if (dev > tol * 3) {
      groups[4].push(pt);
    } else if (dev > tol) {
      groups[3].push(pt);
    } else if (dev < -tol * 3) {
      groups[0].push(pt);
    } else {
      groups[1].push(pt);
    }
  }

  return {
    ...heatmap,
    groups,
  };
}

export function parseDeviationPly(bytes: Uint8Array): DeviationHeatmapData {
  const text = new TextDecoder('ascii').decode(bytes.subarray(0, 4096));
  const lines = text.split('\n');
  let vertexCount = 0;
  let headerEnd = 0;

  for (let i = 0; i < lines.length; i++) {
    const line = lines[i].trim();
    if (line.startsWith('element vertex ')) {
      vertexCount = parseInt(line.split(' ')[2], 10);
    }
    if (line === 'end_header') {
      headerEnd = text.indexOf('end_header') + 'end_header\n'.length;
      break;
    }
  }

  const rawEntries: RawDeviationEntry[] = [];
  const points: [number, number, number][] = [];
  const groups: [number, number, number][][] = [[], [], [], [], []];
  let maxDev = 0;

  const bodyText = new TextDecoder('ascii').decode(bytes.subarray(headerEnd));
  const bodyLines = bodyText.split('\n');

  for (let i = 0; i < Math.min(bodyLines.length, vertexCount); i++) {
    const parts = bodyLines[i].trim().split(/\s+/);
    if (parts.length < 4) continue;
    const x = parseFloat(parts[0]);
    const y = parseFloat(parts[1]);
    const z = parseFloat(parts[2]);
    const dev = parseFloat(parts[3]);
    if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(z)) continue;
    const pt: [number, number, number] = [x, y, z];
    points.push(pt);
    const absDev = Math.abs(dev);
    if (absDev > maxDev) maxDev = absDev;
    rawEntries.push({ point: pt, devMm: dev, normalized: 0 });
    groups[2].push(pt);
  }

  return {
    points,
    colors: HEATMAP_COLORS,
    groups,
    totalCount: points.length,
    maxDeviationMm: maxDev,
    rawEntries,
    units: 'mm',
  };
}
