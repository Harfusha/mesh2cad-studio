(() => {
type Point3 = [number, number, number];
type Segment = [Point3, Point3];

interface ArrowGeometry {
  shaft: Segment;
  head: [Segment, Segment, Segment];
  target: Point3;
}

interface LocalizationService {
  t(key: string, values?: Record<string, string | number>): string;
  localizedError(message: () => string): Error;
}

interface NbvViewer {
  setNbvOverlay?: (data: unknown) => void;
  setGhostWireframe?: (spec: { type: "lines"; params: { segments: number[] } }) => void;
  clearNbvOverlay?: () => void;
  clearGhostWireframe?: () => void;
}

interface NbvOverlayApi {
  computeNbvArrowGeometry(data: unknown): ArrowGeometry;
  buildNbvLineSegments(data: unknown): number[];
  formatNbvGuidance(data: unknown): string;
  uncertaintyToRgb(uncertainty: unknown): [number, number, number];
  renderNbvInViewer(viewer: unknown, data: unknown): boolean;
  clearNbvInViewer(viewer: unknown): boolean;
}

const root = globalThis as typeof globalThis & {
  Scan2CADI18n?: LocalizationService;
  Scan2CADNbvOverlay?: NbvOverlayApi;
};
const localization = root.Scan2CADI18n;
if (!localization) throw new Error("Scan2CAD localization must load before NBV overlay.");
const { t, localizedError } = localization;

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function isCoordinateArray(value: unknown[]): boolean {
  return value.every((coordinate: unknown) => typeof coordinate === "number" && Number.isFinite(coordinate));
}

function computeNbvArrowGeometry(data: unknown): ArrowGeometry {
  const nbvData = asRecord(data);
  const positionValue = nbvData["position"];
  const targetValue = nbvData["look_at"];
  if (!Array.isArray(positionValue) || !Array.isArray(targetValue)) {
    throw localizedError(() => t("nbv.overlay.computeNbvArrowGeometry.invalid.next.view.data"));
  }
  if (positionValue.length !== 3 || !isCoordinateArray(positionValue)
    || targetValue.length !== 3 || !isCoordinateArray(targetValue)) {
    throw localizedError(() => t("nbv.overlay.computeNbvArrowGeometry.invalid.next.view.data.coordinates.must.be.finite"));
  }
  const [px, py, pz] = positionValue as Point3;
  const [lx, ly, lz] = targetValue as Point3;
  const dx = lx - px;
  const dy = ly - py;
  const dz = lz - pz;
  const length = Math.sqrt(dx * dx + dy * dy + dz * dz);
  if (length < 1e-4) {
    throw localizedError(() => t("nbv.overlay.computeNbvArrowGeometry.the.view.direction.is.too.short"));
  }

  const ux = dx / length;
  const uy = dy / length;
  const uz = dz / length;
  const shaftEnd: Point3 = [px + ux * length * 0.8, py + uy * length * 0.8, pz + uz * length * 0.8];
  const headSize = Math.min(25, length * 0.15);
  let ox = -uy;
  let oy = ux;
  let oz = 0;
  const orthogonalLength = Math.sqrt(ox * ox + oy * oy + oz * oz);
  if (orthogonalLength < 1e-3) {
    ox = 1;
    oy = 0;
    oz = 0;
  } else {
    ox /= orthogonalLength;
    oy /= orthogonalLength;
    oz /= orthogonalLength;
  }

  const wing1: Point3 = [
    shaftEnd[0] - ux * headSize + ox * headSize * 0.5,
    shaftEnd[1] - uy * headSize + oy * headSize * 0.5,
    shaftEnd[2] - uz * headSize + oz * headSize * 0.5,
  ];
  const wing2: Point3 = [
    shaftEnd[0] - ux * headSize - ox * headSize * 0.5,
    shaftEnd[1] - uy * headSize - oy * headSize * 0.5,
    shaftEnd[2] - uz * headSize - oz * headSize * 0.5,
  ];
  return {
    shaft: [[px, py, pz], shaftEnd],
    head: [[shaftEnd, wing1], [shaftEnd, wing2], [wing1, wing2]],
    target: [lx, ly, lz],
  };
}

function buildNbvLineSegments(data: unknown): number[] {
  const geometry = computeNbvArrowGeometry(data);
  const segments = [...geometry.shaft[0], ...geometry.shaft[1]];
  for (const [first, second] of geometry.head) segments.push(...first, ...second);
  return segments;
}

function formatNbvGuidance(data: unknown): string {
  if (!data) return t("nbv.overlay.formatNbvGuidance.no.next.view.recommendation");
  const nbvData = asRecord(data);
  const azimuth = Math.round(Number(nbvData["azimuth_deg"]) || 0);
  const elevation = Math.round(Number(nbvData["elevation_deg"]) || 0);
  const gain = nbvData["expected_gain"];
  const guidance = typeof gain === "number" && Number.isFinite(gain) && gain <= 0
    ? t("nbv.guidance.noGain")
    : nbvData["recommends_flip"] === true ? t("nbv.guidance.flip") : t("nbv.guidance.capture");
  return t("nbv.overlay.formatNbvGuidance.suggested.view.azimuth.elevation", {
    p1: azimuth, p2: elevation, p3: guidance,
  });
}

function uncertaintyToRgb(uncertainty: unknown): [number, number, number] {
  const value = Number(uncertainty);
  if (uncertainty === null || uncertainty === undefined || !Number.isFinite(value)) return [128, 128, 128];
  const normalized = Math.max(0, Math.min(1, value));
  if (normalized < 0.5) return [Math.round(255 * normalized * 2), 255, 0];
  return [255, Math.round(255 * (2 - normalized * 2)), 0];
}

function asViewer(value: unknown): NbvViewer | null {
  return typeof value === "object" && value !== null ? value as NbvViewer : null;
}

function renderNbvInViewer(viewerValue: unknown, data: unknown): boolean {
  const viewer = asViewer(viewerValue);
  if (!viewer) return false;
  try {
    if (typeof viewer.setNbvOverlay === "function") {
      viewer.setNbvOverlay(data);
      return true;
    }
    if (typeof viewer.setGhostWireframe === "function") {
      viewer.setGhostWireframe({ type: "lines", params: { segments: buildNbvLineSegments(data) } });
      return true;
    }
  } catch {
    return false;
  }
  return false;
}

function clearNbvInViewer(viewerValue: unknown): boolean {
  const viewer = asViewer(viewerValue);
  if (!viewer) return false;
  if (typeof viewer.clearNbvOverlay === "function") {
    viewer.clearNbvOverlay();
    return true;
  }
  if (typeof viewer.clearGhostWireframe === "function") {
    viewer.clearGhostWireframe();
    return true;
  }
  return false;
}

root.Scan2CADNbvOverlay = {
  computeNbvArrowGeometry,
  buildNbvLineSegments,
  formatNbvGuidance,
  uncertaintyToRgb,
  renderNbvInViewer,
  clearNbvInViewer,
};
})();
