(() => {
interface LocalizationService {
  t(key: string, values?: Record<string, string | number>): string;
  localizedError(message: () => string): Error;
}

type Point3 = [number, number, number];

interface CleaningUnitsApi {
  coordinateUnitLabel(coordinateSpace: string | null | undefined): string;
  formatInputValue(value: unknown, digits?: number): string;
  formatCaliperResult(distance: number, deltas: readonly [number, number, number], units: string): string;
  boundaryPointsForPreview(points: unknown, previewUnits: string, scale: number): Point3[];
}

const root = globalThis as typeof globalThis & {
  Scan2CADI18n?: LocalizationService;
  Scan2CADCleaningUnits?: CleaningUnitsApi;
};
const localization = root.Scan2CADI18n;
if (!localization) throw new Error("Scan2CAD localization must load before cleaning units.");
const { t, localizedError } = localization;

function coordinateUnitLabel(coordinateSpace: string | null | undefined): string {
  return coordinateSpace === "MM" ? "mm" : t("ui.span.scan.units");
}

function formatInputValue(value: unknown, digits = 3): string {
  if (value === null || value === undefined || value === "") return "";
  const number = Number(value);
  return Number.isFinite(number) ? number.toFixed(digits) : "";
}

function formatCaliperResult(distance: number, deltas: readonly [number, number, number], units: string): string {
  const unit = units === "mm" ? "mm" : t("viewer.setPreview.in.scan.units");
  return t("cleaning.units.formatCaliperResult.estimated.distance.axis.differences", {
    p1: distance.toFixed(3), p2: unit, p3: deltas.map(value => value.toFixed(2)).join(" × "),
  });
}

function isPoint3(value: unknown): value is Point3 {
  return Array.isArray(value) && value.length === 3 && value.every(Number.isFinite);
}

function boundaryPointsForPreview(points: unknown, previewUnits: string, scale: number): Point3[] {
  if (!Array.isArray(points) || points.length > 256 || !Number.isFinite(scale) || scale <= 0) {
    throw localizedError(() => t("cleaning.units.boundaryPointsForPreview.invalid.preview.source"));
  }
  const divisor = previewUnits === "mm" ? 1 : scale;
  return points.map((point: unknown) => {
    if (!isPoint3(point)) {
      throw localizedError(() => t("cleaning.units.boundaryPointsForPreview.invalid.preview.points"));
    }
    return point.map(value => value / divisor) as Point3;
  });
}

root.Scan2CADCleaningUnits = { coordinateUnitLabel, formatInputValue, formatCaliperResult, boundaryPointsForPreview };
})();
