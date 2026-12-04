(() => {
  type Point3 = [number, number, number];
  type Triangle = [number, number, number];
  type TrianglePoints = [Point3, Point3, Point3];
  type FaceBinding = { feature_id: string; parameter_key: string; label: string } | null;
  interface Bounds { min: Point3; max: Point3 }
  interface PreparedCadPreview {
    hasMesh: boolean;
    points: Point3[];
    vertices: Point3[];
    faces: Triangle[];
    triangles: TrianglePoints[];
    faceBindings: FaceBinding[];
    units: string;
    frameId: string | null;
    sourceKind: string;
    samplingResolution: number | null;
    bounds: Bounds | null;
  }
  interface LocalizationService {
    t(key: string): string;
    localizedError(message: () => string): Error;
  }
  interface Dependencies {
    Scan2CADI18n?: LocalizationService;
    Scan2CADViewerPicking?: { validatePointCloud(value: unknown, maximum: number): Point3[] };
    Scan2CADViewerCadPreview?: { prepare(value: unknown): PreparedCadPreview };
  }

  const root = globalThis as typeof globalThis & Dependencies;
  const localization = root.Scan2CADI18n;
  const picking = root.Scan2CADViewerPicking;
  if (!localization || !picking) throw new Error('Scan2CAD CAD-preview dependencies must load first.');
  const { t, localizedError } = localization;
  const { validatePointCloud } = picking;

  function isRecord(value: unknown): value is Record<string, unknown> {
    return typeof value === 'object' && value !== null && !Array.isArray(value);
  }

  function isPoint3(value: unknown): value is Point3 {
    return Array.isArray(value) && value.length === 3
      && value.every(component => typeof component === 'number' && Number.isFinite(component));
  }

  function invalid(key: string): never {
    throw localizedError(() => t(key));
  }

  function readBounds(value: unknown): Bounds | null {
    if (value === undefined || value === null) return null;
    if (!isRecord(value) || !isPoint3(value['min']) || !isPoint3(value['max'])) {
      invalid('viewer.setCadPreview.invalid.cad.preview');
    }
    const min = value['min'];
    const max = value['max'];
    if (min.some((coordinate, index) => coordinate > max[index]!)) {
      invalid('viewer.setCadPreview.invalid.cad.preview');
    }
    return { min, max };
  }

  function readFace(value: unknown, vertexCount: number): Triangle | null {
    if (!Array.isArray(value) || value.length !== 3 || !value.every(index =>
      Number.isSafeInteger(index) && index >= 0 && index < vertexCount)) return null;
    return [value[0] as number, value[1] as number, value[2] as number];
  }

  function prepare(value: unknown): PreparedCadPreview {
    if (!isRecord(value) || value['status'] !== 'PREVIEW_ONLY') {
      invalid('viewer.setCadPreview.invalid.cad.preview');
    }
    const displayPoints = value['display_points'];
    const rawVertices = value['display_vertices'];
    const rawFaces = value['display_faces'];
    const hasMesh = Array.isArray(rawVertices) && Array.isArray(rawFaces);
    if (!Array.isArray(displayPoints) && !hasMesh) invalid('viewer.setCadPreview.invalid.cad.preview');
    if (Array.isArray(displayPoints) && displayPoints.length > 5000) {
      invalid('viewer.setCadPreview.the.cad.preview.is.too.large');
    }
    if (hasMesh && (rawVertices.length > 30000 || rawFaces.length > 20000 || !rawFaces.length)) {
      invalid('viewer.setCadPreview.the.cad.surface.preview.is.too.large');
    }

    let vertices: Point3[] = [];
    let faces: Triangle[] = [];
    let faceBindings: FaceBinding[] = [];
    if (hasMesh) {
      try {
        vertices = validatePointCloud(rawVertices, 30000);
      } catch {
        invalid('viewer.setCadPreview.invalid.cad.surface.vertices');
      }
      faces = rawFaces.map(face => {
        const triangle = readFace(face, vertices.length);
        return triangle ?? invalid('viewer.setCadPreview.invalid.cad.surface.triangles');
      });
      const rawBindings = value['display_face_bindings'];
      if (Array.isArray(rawBindings) && rawBindings.length === faces.length) {
        faceBindings = rawBindings.map(binding => {
          if (binding === null) return null;
          if (!isRecord(binding) || typeof binding['parameter_key'] !== 'string'
            || typeof binding['feature_id'] !== 'string') {
            invalid('viewer.setCadPreview.invalid.cad.face.bindings');
          }
          return {
            parameter_key: binding['parameter_key'],
            feature_id: binding['feature_id'],
            label: typeof binding['label'] === 'string' ? binding['label'] : binding['feature_id'],
          };
        });
      }
    }

    let points: Point3[];
    if (Array.isArray(displayPoints)) {
      try {
        points = validatePointCloud(displayPoints, 5000);
      } catch {
        invalid('viewer.setCadPreview.invalid.cad.preview.points');
      }
    } else {
      points = vertices.map(point => [...point]);
    }
    const samplingEstimate = value['sampling_resolution_mm_estimate'];
    const samplingResolution = value['sampling_resolution_mm'];
    const units = value['units'];
    const frameId = value['frame_id'];
    const sourceKind = value['source_kind'];
    return {
      hasMesh,
      points,
      vertices,
      faces,
      triangles: faces.map(([a, b, c]) => [vertices[a]!, vertices[b]!, vertices[c]!]),
      faceBindings,
      units: typeof units === 'string' ? units : 'source_units',
      frameId: typeof frameId === 'string' ? frameId : null,
      sourceKind: typeof sourceKind === 'string' ? sourceKind : 'CAD_PREVIEW',
      samplingResolution: typeof samplingEstimate === 'number' && Number.isFinite(samplingEstimate)
        ? samplingEstimate
        : typeof samplingResolution === 'number' && Number.isFinite(samplingResolution) ? samplingResolution : null,
      bounds: readBounds(value['bounds']),
    };
  }

  root.Scan2CADViewerCadPreview = { prepare };
})();
