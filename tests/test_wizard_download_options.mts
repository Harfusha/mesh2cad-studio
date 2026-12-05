import assert from "node:assert/strict";
import test from "node:test";
import { createWizardDownloadOptions } from "../web/app/wizard-download-options.mts";

const translate = (key: string): string => key;

test("builds artifact-bound downloads and prefers mesh loader over candidate script", () => {
  const items = createWizardDownloadOptions({
    projectId: "project-id",
    candidateId: "candidate-id",
    openSurface: false,
    translate,
    artifacts: {
      "model.step": { id: "step-id", sha256: "step-hash" },
      "model.stl": { id: "stl-id", sha256: "stl-hash" },
      "deviation_heatmap.ply": { id: "heat-id", sha256: "heat-hash" },
      "model.py": { id: "script-id", sha256: "script-hash" },
      "model.mesh.py": { id: "mesh-id", sha256: "mesh-hash" },
    },
  });

  assert.deepEqual(items.map(({ icon }) => icon), ["STEP", "ZIP", "STL", "DXF", "PLY", "PY"]);
  assert.deepEqual(items.map(({ url }) => url), [
    "/api/v1/projects/project-id/artifacts/step-id",
    "/api/v1/projects/project-id/cad/candidates/candidate-id/bundle.zip",
    "/api/v1/projects/project-id/artifacts/stl-id",
    "/api/v1/projects/project-id/cad/candidates/candidate-id/dxf",
    "/api/v1/projects/project-id/artifacts/heat-id",
    "/api/v1/projects/project-id/artifacts/mesh-id",
  ]);
  assert.equal(items[0]?.primary, true);
  assert.equal(items[0]?.sha256, "step-hash");
  assert.equal(items[0]?.integrityRequired, true);
  assert.equal(items[1]?.integrityRequired, false);
  assert.equal(items[5]?.filename, "model.mesh.py");
  assert.equal(items[5]?.sha256, "mesh-hash");
});

test("omits DXF for an open surface and selects truthful STEP and script copy", () => {
  const items = createWizardDownloadOptions({
    projectId: "project-id",
    candidateId: "candidate-id",
    openSurface: true,
    translate,
    artifacts: {
      "model.step": { id: "step-id" },
      "model.py": { id: "script-id" },
    },
  });
  const step = items.find(({ icon }) => icon === "STEP");
  const script = items.find(({ icon }) => icon === "PY");

  assert.equal(items.some(({ icon }) => icon === "DXF"), false);
  assert.equal(step?.title(), "app.renderWizardDownloads.open.surface.step");
  assert.equal(step?.desc(), "app.renderWizardDownloads.the.surface.is.not.a.closed.solid.missing");
  assert.equal(script?.desc(), "app.renderWizardDownloads.example.step.loader.for.cadquery.this.is.not");
});

test("omits unavailable artifacts while retaining bundle and DXF routes", () => {
  const items = createWizardDownloadOptions({
    projectId: "project-id",
    candidateId: "candidate-id",
    openSurface: false,
    translate,
    artifacts: { "model.step": { sha256: "missing-id" }, "model.stl": null },
  });

  assert.deepEqual(items.map(({ icon }) => icon), ["ZIP", "DXF"]);
  assert.equal(items.every(({ url }) => url.length > 0), true);
});

test("resolves localized labels lazily after locale changes", () => {
  let locale = "en";
  const items = createWizardDownloadOptions({
    projectId: "project-id",
    candidateId: "candidate-id",
    openSurface: false,
    translate: (key) => `${locale}:${key}`,
    artifacts: { "model.step": { id: "step-id" } },
  });
  const step = items.find(({ icon }) => icon === "STEP");
  assert.ok(step);
  assert.match(step.title(), /^en:/);
  locale = "cs";
  assert.match(step.title(), /^cs:/);
});
