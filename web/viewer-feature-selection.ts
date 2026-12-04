(() => {
  type Point3 = [number, number, number];
  type Triangle = [Point3, Point3, Point3];
  interface FaceBinding { feature_id?: string }
  interface SelectionData {
    points: readonly Point3[];
    triangles: readonly Triangle[];
    bindings: readonly (FaceBinding | null)[];
    scanFrameId: string | null;
    cadFrameId: string | null;
    scanUnits: string;
    cadUnits: string;
    scanSamplingResolution: number | null;
    cadSamplingResolution: number | null;
  }
  interface Dependencies {
    getData(): SelectionData;
    setSelection(featureId: string): void;
    setFeatureScanPoints(points: Point3[]): void;
    pickFeaturePoints(candidates: Point3[], tolerance: number, featureId: string): Point3[];
    draw(): void;
  }
  interface Controller { select(featureId: unknown): boolean }

  function create(dependencies: Dependencies): Controller {
    return {
      select(featureId: unknown): boolean {
        const data = dependencies.getData();
        if (typeof featureId !== 'string' || !data.bindings.some(binding => binding?.feature_id === featureId)) return false;
        dependencies.setSelection(featureId);
        dependencies.setFeatureScanPoints([]);
        const scanResolution = data.scanSamplingResolution;
        const cadResolution = data.cadSamplingResolution;
        if (data.scanFrameId && data.scanFrameId === data.cadFrameId
          && data.scanUnits === 'mm' && data.cadUnits === 'mm'
          && typeof scanResolution === 'number' && Number.isFinite(scanResolution) && scanResolution > 0
          && typeof cadResolution === 'number' && Number.isFinite(cadResolution) && cadResolution > 0) {
          const tolerance = Math.max(scanResolution, cadResolution) * 3;
          const min: Point3 = [Infinity, Infinity, Infinity];
          const max: Point3 = [-Infinity, -Infinity, -Infinity];
          for (let index = 0; index < data.triangles.length; index++) {
            if (data.bindings[index]?.feature_id !== featureId) continue;
            for (const point of data.triangles[index]!) {
              for (const axis of [0, 1, 2] as const) {
                min[axis] = Math.min(min[axis], point[axis]);
                max[axis] = Math.max(max[axis], point[axis]);
              }
            }
          }
          const candidates = data.points.filter(point => point.every((coordinate, axis) =>
            coordinate >= min[axis]! - tolerance && coordinate <= max[axis]! + tolerance));
          dependencies.setFeatureScanPoints(dependencies.pickFeaturePoints(candidates, tolerance, featureId));
        }
        dependencies.draw();
        return true;
      },
    };
  }

  const root = globalThis as typeof globalThis & {
    Scan2CADViewerFeatureSelection?: { create: typeof create };
  };
  root.Scan2CADViewerFeatureSelection = { create };
})();
