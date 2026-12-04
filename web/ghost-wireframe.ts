(() => {
interface GhostWireframeApi {
  buildGhostWireframe(type: string, params: unknown): number[];
}

const root = globalThis as typeof globalThis & { Scan2CADGhostWireframe?: GhostWireframeApi };

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function numberArray(value: unknown): value is number[] {
  return Array.isArray(value) && value.every(item => typeof item === 'number' && Number.isFinite(item));
}

function numberOrDefault(value: unknown, fallback: number): number {
  if (!value) return fallback;
  const parsed = typeof value === 'number' ? value : typeof value === 'string' ? Number(value) : NaN;
  return Number.isFinite(parsed) ? parsed : fallback;
}

function buildGhostWireframe(type: string, rawParams: unknown): number[] {
  const params = asRecord(rawParams);
  const lines = numberArray(params['segments']) ? params['segments']
    : numberArray(params['lines']) ? params['lines'] : [];
  if (type === 'lines' || type === 'LINES') return lines;

  const generated: number[] = [];
  if (type === 'cylinder' || type === 'sleeve') {
    const radius = numberOrDefault(params['radius'] || params['outer_radius'], 20);
    const height = numberOrDefault(params['height'], 40);
    const bottom = -height / 2;
    const top = height / 2;
    const segments = 24;
    for (let index = 0; index < segments; index++) {
      const start = index * 2 * Math.PI / segments;
      const end = (index + 1) * 2 * Math.PI / segments;
      generated.push(radius * Math.cos(start), radius * Math.sin(start), bottom,
        radius * Math.cos(end), radius * Math.sin(end), bottom);
      generated.push(radius * Math.cos(start), radius * Math.sin(start), top,
        radius * Math.cos(end), radius * Math.sin(end), top);
    }
    for (let index = 0; index < 4; index++) {
      const angle = index * Math.PI / 2;
      generated.push(radius * Math.cos(angle), radius * Math.sin(angle), bottom,
        radius * Math.cos(angle), radius * Math.sin(angle), top);
    }
    const bore = params['bore_radius'];
    if (type === 'sleeve' && bore) {
      const boreRadius = numberOrDefault(bore, 0);
      if (boreRadius !== 0) {
        for (let index = 0; index < segments; index++) {
          const start = index * 2 * Math.PI / segments;
          const end = (index + 1) * 2 * Math.PI / segments;
          generated.push(boreRadius * Math.cos(start), boreRadius * Math.sin(start), bottom,
            boreRadius * Math.cos(end), boreRadius * Math.sin(end), bottom);
          generated.push(boreRadius * Math.cos(start), boreRadius * Math.sin(start), top,
            boreRadius * Math.cos(end), boreRadius * Math.sin(end), top);
        }
        for (let index = 0; index < 4; index++) {
          const angle = index * Math.PI / 2;
          generated.push(boreRadius * Math.cos(angle), boreRadius * Math.sin(angle), bottom,
            boreRadius * Math.cos(angle), boreRadius * Math.sin(angle), top);
        }
      }
    }
  } else if (type === 'box') {
    const halfLength = numberOrDefault(params['length'] || params['x'], 30) / 2;
    const halfWidth = numberOrDefault(params['width'] || params['y'], 30) / 2;
    const halfHeight = numberOrDefault(params['height'] || params['z'], 20) / 2;
    const edges = [
      [-halfLength, -halfWidth, -halfHeight, halfLength, -halfWidth, -halfHeight],
      [halfLength, -halfWidth, -halfHeight, halfLength, halfWidth, -halfHeight],
      [halfLength, halfWidth, -halfHeight, -halfLength, halfWidth, -halfHeight],
      [-halfLength, halfWidth, -halfHeight, -halfLength, -halfWidth, -halfHeight],
      [-halfLength, -halfWidth, halfHeight, halfLength, -halfWidth, halfHeight],
      [halfLength, -halfWidth, halfHeight, halfLength, halfWidth, halfHeight],
      [halfLength, halfWidth, halfHeight, -halfLength, halfWidth, halfHeight],
      [-halfLength, halfWidth, halfHeight, -halfLength, -halfWidth, halfHeight],
      [-halfLength, -halfWidth, -halfHeight, -halfLength, -halfWidth, halfHeight],
      [halfLength, -halfWidth, -halfHeight, halfLength, -halfWidth, halfHeight],
      [halfLength, halfWidth, -halfHeight, halfLength, halfWidth, halfHeight],
      [-halfLength, halfWidth, -halfHeight, -halfLength, halfWidth, halfHeight],
    ];
    for (const edge of edges) generated.push(...edge);
  }
  return generated;
}

root.Scan2CADGhostWireframe = { buildGhostWireframe };
})();
