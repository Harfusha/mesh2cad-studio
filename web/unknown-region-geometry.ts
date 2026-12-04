(() => {
type Point3 = [number, number, number];
type Segment3 = [Point3, Point3];

interface LocalizationService {
  t(key: string): string;
  localizedError(message: () => string): Error;
}

interface UnknownRegionGeometryApi {
  boxEdges(region: unknown): Segment3[];
  candidateUnknownRegions(document: unknown): unknown[];
  candidateObservedOpenBoundaries(document: unknown): unknown[];
}

const EDGES: [number, number][] = [
  [0, 1], [0, 2], [0, 4], [1, 3], [1, 5], [2, 3],
  [2, 6], [3, 7], [4, 5], [4, 6], [5, 7], [6, 7],
];
const root = globalThis as typeof globalThis & {
  Scan2CADI18n?: LocalizationService;
  Scan2CADUnknownRegionGeometry?: UnknownRegionGeometryApi;
};
const localization = root.Scan2CADI18n;
if (!localization) throw new Error("Scan2CAD localization must load before unknown-region geometry.");
const { t, localizedError } = localization;

function isFinitePoint3(value: unknown): value is Point3 {
  return Array.isArray(value)
    && value.length === 3
    && value.every((coordinate: unknown) => typeof coordinate === "number" && Number.isFinite(coordinate));
}

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? value as Record<string, unknown>
    : {};
}

function boxEdges(value: unknown): Segment3[] {
  const region = asRecord(value);
  const minimum = region["min"];
  const maximum = region["max"];
  if (!isFinitePoint3(minimum) || !isFinitePoint3(maximum)
    || minimum[0] > maximum[0] || minimum[1] > maximum[1] || minimum[2] > maximum[2]) {
    throw localizedError(() => t("viewer.setUnknownRegions.invalid.unknown.region"));
  }
  const corners: Point3[] = Array.from({ length: 8 }, (_, bits) => [0, 1, 2].map(axis =>
    (bits & (1 << axis)) ? maximum[axis] : minimum[axis],
  ) as Point3);
  return EDGES.map(([start, end]) => [corners[start]!, corners[end]!]);
}

function readRegionList(document: unknown, source: "unknown_regions" | "observed_open_boundaries"): unknown[] {
  const rootDocument = asRecord(document);
  const lineage = asRecord(rootDocument["lineage"]);
  const validation = asRecord(rootDocument["validation"]);
  const lineageValue = lineage[source];
  if (Array.isArray(lineageValue)) return lineageValue;
  const validationValue = validation[source];
  return Array.isArray(validationValue) ? validationValue : [];
}

const api: UnknownRegionGeometryApi = {
  boxEdges,
  candidateUnknownRegions: document => readRegionList(document, "unknown_regions"),
  candidateObservedOpenBoundaries: document => readRegionList(document, "observed_open_boundaries"),
};
root.Scan2CADUnknownRegionGeometry = api;
})();
