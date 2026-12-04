(() => {
type Point3 = [number, number, number];
type ProjectedPoint = [number, number, number];
type ProtectedRegionInput = { center: Point3; radius: number };
type Region = { rings: readonly (readonly Point3[])[] };

interface Dependencies {
  overlay: SVGSVGElement | null;
  getLayerVisible(): boolean;
  hasPoints(): boolean;
  getRegions(): readonly Region[];
  setRegions(regions: Region[]): void;
  getViewport(): { width: number; height: number };
  createProjector(width: number, height: number): ((point: Point3) => ProjectedPoint) | null;
  project(point: Point3, width: number, height: number): ProjectedPoint;
  createElement(): SVGPolylineElement;
  localizedError(message: () => string): Error;
  translate(key: string): string;
  draw(): void;
}

interface Controller { render(): void; set(value: unknown): void }

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isProtectedRegion(value: unknown): value is ProtectedRegionInput {
  if (!isRecord(value)) return false;
  const center = value['center'];
  const radius = value['radius'];
  return Array.isArray(center) && center.length === 3
    && center.every(item => typeof item === 'number' && Number.isFinite(item))
    && typeof radius === 'number' && Number.isFinite(radius) && radius > 0;
}

function create(dependencies: Dependencies): Controller {
  return {
    set(value: unknown): void {
      if (!Array.isArray(value) || value.length > 32 || !value.every(isProtectedRegion)) {
        throw dependencies.localizedError(() => dependencies.translate('viewer.setProtectedRegions.invalid.protected.regions'));
      }
      const regions = value.map(region => ({
        rings: ([[0, 1], [0, 2], [1, 2]] as const).map(([a, b]) => Array.from({ length: 49 }, (_, index) => {
          const angle = index * 2 * Math.PI / 48;
          const point: Point3 = [...region.center];
          point[a] += region.radius * Math.cos(angle);
          point[b] += region.radius * Math.sin(angle);
          return point;
        })),
      }));
      dependencies.setRegions(regions);
      dependencies.draw();
    },
    render(): void {
      const overlay = dependencies.overlay;
      if (!overlay) return;
      overlay.replaceChildren();
      const regions = dependencies.getRegions();
      if (!dependencies.getLayerVisible() || !regions.length || !dependencies.hasPoints()) {
        overlay.classList.remove('is-visible');
        return;
      }
      const viewport = dependencies.getViewport();
      const width = viewport.width || 960;
      const height = viewport.height || 330;
      const project = dependencies.createProjector(width, height);
      overlay.setAttribute('viewBox', `0 0 ${width} ${height}`);
      overlay.classList.add('is-visible');
      for (const region of regions) {
        for (const ring of region.rings) {
          const points = ring.map(point => {
            const [x, y] = project ? project(point) : dependencies.project(point, width, height);
            return `${x},${y}`;
          });
          const polyline = dependencies.createElement();
          polyline.setAttribute('points', points.join(' '));
          overlay.appendChild(polyline);
        }
      }
    },
  };
}

const root = globalThis as typeof globalThis & { Scan2CADViewerProtectedRegions?: { create: typeof create } };
root.Scan2CADViewerProtectedRegions = { create };
})();
