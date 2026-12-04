import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";

interface CleaningUnits {
  coordinateUnitLabel(coordinateSpace: string | null | undefined): string;
  formatInputValue(value: unknown, digits?: number): string;
  formatCaliperResult(distance: number, deltas: readonly [number, number, number], units: string): string;
  boundaryPointsForPreview(points: unknown, previewUnits: string, scale: number): [number, number, number][];
}

let locale = "en";
const translations: Record<string, Record<string, string>> = {
  en: {
    "ui.span.scan.units": "scan units",
    "viewer.setPreview.in.scan.units": "scan units",
    "cleaning.units.formatCaliperResult.estimated.distance.axis.differences": "Estimated {p1} {p2}; differences {p3}",
    "cleaning.units.boundaryPointsForPreview.invalid.preview.source": "Invalid preview source",
    "cleaning.units.boundaryPointsForPreview.invalid.preview.points": "Invalid preview points",
  },
  cs: {
    "ui.span.scan.units": "jednotky skenu",
    "viewer.setPreview.in.scan.units": "v jednotkách skenu",
    "cleaning.units.formatCaliperResult.estimated.distance.axis.differences": "Odhad {p1} {p2}; rozdíly {p3}",
    "cleaning.units.boundaryPointsForPreview.invalid.preview.source": "Neplatné podklady náhledu",
    "cleaning.units.boundaryPointsForPreview.invalid.preview.points": "Neplatné body náhledu",
  },
};
const i18n = {
  t(key: string, values: Record<string, string | number> = {}): string {
    return Object.entries(values).reduce((message, [name, value]) => message.replaceAll(`{${name}}`, String(value)), translations[locale]?.[key] ?? key);
  },
  localizedError(message: () => string): Error { return new Error(message()); },
};
const context = { Scan2CADI18n: i18n } as vm.Context & { Scan2CADCleaningUnits?: CleaningUnits };
context["globalThis"] = context;
context["window"] = context;
vm.runInNewContext(readFileSync(path.resolve("web/dist/cleaning-units.js"), "utf8"), context);
const units = context.Scan2CADCleaningUnits;
assert.ok(units);

test("keeps scan units distinct from calibrated millimeters", () => {
  assert.equal(units.coordinateUnitLabel("MM"), "mm");
  assert.equal(units.coordinateUnitLabel("SOURCE_UNITS"), "scan units");
  locale = "cs";
  assert.equal(units.coordinateUnitLabel(null), "jednotky skenu");
});

test("formats estimated caliper values in the selected coordinate units", () => {
  locale = "en";
  assert.match(units.formatCaliperResult(12.5, [3, 4, 5], "mm"), /12\.500 mm/);
  locale = "cs";
  assert.match(units.formatCaliperResult(12.5, [3, 4, 5], "source_units"), /v jednotkách skenu/);
});

test("formats cleaning inputs with useful precision and keeps missing values empty", () => {
  assert.equal(units.formatInputValue(37.7956886), "37.796");
  assert.equal(units.formatInputValue(-43.4401588), "-43.440");
  assert.equal(units.formatInputValue(0.7461326, 4), "0.7461");
  assert.equal(units.formatInputValue(0), "0.000");
  assert.equal(units.formatInputValue(null), "");
  assert.equal(units.formatInputValue(undefined), "");
  assert.equal(units.formatInputValue(""), "");
  assert.equal(units.formatInputValue(Number.POSITIVE_INFINITY), "");
});

test("scales bounded preview points and rejects malformed geometry", () => {
  assert.deepEqual(units.boundaryPointsForPreview([[10, 20, 30]], "source_units", 10), [[1, 2, 3]]);
  assert.deepEqual(units.boundaryPointsForPreview([[10, 20, 30]], "mm", 10), [[10, 20, 30]]);
  assert.throws(() => units.boundaryPointsForPreview([[10, 20, 30]], "source_units", 0), /Neplatné podklady/);
  assert.throws(() => units.boundaryPointsForPreview([[10, Number.NaN, 30]], "mm", 1), /Neplatné body/);
  assert.throws(() => units.boundaryPointsForPreview(Array.from({ length: 257 }, () => [0, 0, 0]), "mm", 1), /Neplatné podklady/);
});
