import assert from "node:assert/strict";
import test from "node:test";
import type { isOpenSurfaceCandidate as IsOpenSurfaceCandidate } from "../web/app/candidate-guards.mts";

const { isOpenSurfaceCandidate } = await import(new URL("../web/dist/app/candidate-guards.mjs", import.meta.url).href) as {
  isOpenSurfaceCandidate: typeof IsOpenSurfaceCandidate;
};

test("recognizes each persisted open-surface signal", () => {
  const cases: unknown[] = [
    { validation: { status: "OPEN_SURFACE" } },
    { validation: { candidate_kind: "OPEN_SURFACE" } },
    { validation: { surface_representation: "OPEN_SURFACE" } },
    { validation: { solid_count: 0 } },
    { result_assessment: { geometry_status: "OPEN_SURFACE" } },
    { lineage: { result_assessment: { geometry_status: "OPEN_SURFACE" } } },
  ];

  for (const candidate of cases) assert.equal(isOpenSurfaceCandidate(candidate), true);
});

test("does not infer an open surface from unrelated or malformed data", () => {
  for (const candidate of [
    null,
    undefined,
    "OPEN_SURFACE",
    { validation: { status: "VALID", solid_count: 1 } },
    { result_assessment: "invalid", lineage: { result_assessment: { geometry_status: "OPEN_SURFACE" } } },
  ]) assert.equal(isOpenSurfaceCandidate(candidate), false);
});
