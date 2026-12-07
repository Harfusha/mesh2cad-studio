// These regression cases explicitly exercise Czech copy; first-run English is tested in test_i18n.cjs.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFileSync } from "node:fs";
import path from "node:path";
import test from "node:test";
import {
  confirmedCommonScanScale,
  confirmedMultiscanCandidateReadiness,
  listPendingMultiscanReviews,
  originalScanAssetIds,
  resolveConfirmedMultiscanAsset,
} from "../web/dist/app/multiscan-review.mjs";

const require = createRequire(import.meta.url);
const i18nCore = require("../web/dist/app/i18n-core.js") as { setLocale(locale: "cs"): string };
const messages = require("../web/dist/app/locales/messages.js") as { cs: Record<string, string> };
i18nCore.setLocale("cs");
const studio = readFileSync(path.resolve("web/index.html"), "utf8");
const app = readFileSync(path.resolve("web/app.js"), "utf8");
const multiscanView = readFileSync(path.resolve("web/app/multiscan-review-view.mts"), "utf8");
const multiscanActions = readFileSync(path.resolve("web/app/multiscan-review-actions.mts"), "utf8");
const multiscanAdjustment = readFileSync(path.resolve("web/app/multiscan-adjustment-action.mts"), "utf8");
const multiscanOpenAction = readFileSync(path.resolve("web/app/saved-multiscan-open-action.mts"), "utf8");
const scansRouteSource = readFileSync(path.resolve("scan2cad_recovery/routes/scans.py"), "utf8");
const mcpSource = readFileSync(path.resolve("scan2cad_recovery/mcp_server.py"), "utf8");

test("saved project lists only pending multiscan reviews and preserves source identities", () => {
  const items = [
    {
      id: "older", type: "MULTISCAN_REGISTRATION", status: "REVIEW_REQUIRED",
      updated_at: "2026-11-10T08:00:00Z",
      payload: { sources: [{ asset_id: "a", original_name: "front.ply" }, { asset_id: "b", original_name: "back.ply" }] },
    },
    { id: "done", type: "MULTISCAN_REGISTRATION", status: "COMPLETE", updated_at: "2026-11-10T08:30:00Z", payload: { sources: [] } },
    {
      id: "newer", type: "MULTISCAN_REGISTRATION", status: "REVIEW_REQUIRED",
      updated_at: "2026-11-10T09:00:00Z", payload: { sources: [{ asset_id: "c", original_name: "left.ply" }] },
    },
    { id: "cleaning", type: "SCAN_CLEANING", status: "REVIEW_REQUIRED", updated_at: "2026-11-10T10:00:00Z", payload: { sources: [] } },
  ];
  assert.deepEqual(listPendingMultiscanReviews(items), [
    { id: "newer", sourceAssetIds: ["c"], sourceNames: ["left.ply"], updatedAt: "2026-11-10T09:00:00Z" },
    { id: "older", sourceAssetIds: ["a", "b"], sourceNames: ["front.ply", "back.ply"], updatedAt: "2026-11-10T08:00:00Z" },
  ]);
});

test("pending multiscan reviews read the project workflow contract", () => {
  assert.deepEqual(listPendingMultiscanReviews([{
    workflow_id: "flat-review", type: "MULTISCAN_REGISTRATION", status: "REVIEW_REQUIRED",
    updated_at: "2026-11-10T08:45:00Z", sources: [{ asset_id: "front", original_name: "front.ply" }],
  }]), []);
});

test("confirmation uses verified merged asset without inventing a missing record", () => {
  const reported = { asset_id: "merged-1", original_name: "Sloučený náhled skenů.ply", calibrated: false };
  const existing = { ...reported, calibrated: true };
  const confirmation = { status: "CONFIRMED", derived_asset_id: "merged-1", source_unchanged: true, asset: reported };
  assert.equal(resolveConfirmedMultiscanAsset(confirmation, [existing]), existing);
  assert.equal(resolveConfirmedMultiscanAsset(confirmation, []), reported);
  assert.throws(() => resolveConfirmedMultiscanAsset({ ...confirmation, asset: { asset_id: "merged-1" } }, []));
  assert.throws(
    () => resolveConfirmedMultiscanAsset({ ...confirmation, asset: undefined }, [existing]),
    (error: unknown) => error instanceof Error && error.message === "Server nepotvrdil vytvoření sloučeného skenu. Načtěte projekt znovu a zkuste to znovu.",
  );
});

test("confirmed mesh with confirmed scale can continue directly to a CAD draft", () => {
  assert.equal(confirmedMultiscanCandidateReadiness({
    status: "CONFIRMED", derived_asset_id: "merged", source_unchanged: true,
    asset: { asset_id: "merged", calibrated: true }, surface_mesh: { status: "READY" },
    unknown_regions: "Zakryté plochy zůstávají neznámé.",
  }), "READY");
});

test("multiscan continuation asks for scale or mesh when evidence is insufficient", () => {
  assert.equal(confirmedMultiscanCandidateReadiness({
    status: "CONFIRMED", derived_asset_id: "merged", source_unchanged: true,
    asset: { asset_id: "merged", calibrated: false }, surface_mesh: { status: "READY" },
  }), "SCALE_REQUIRED");
  assert.equal(confirmedMultiscanCandidateReadiness({
    status: "CONFIRMED", derived_asset_id: "merged", source_unchanged: true,
    asset: { asset_id: "merged", calibrated: true }, surface_mesh: { status: "MIXED_INPUTS" },
  }), "SURFACE_MESH_REQUIRED");
});

test("later uploads reuse original scans and exclude merged or CAD-derived assets", () => {
  assert.deepEqual(originalScanAssetIds([
    { asset_id: "front", source_kind: "SCAN" }, { asset_id: "back", source_kind: "SCAN" },
    { asset_id: "merged", source_kind: "SCAN" }, { asset_id: "cad-source", source_kind: "DERIVED_CAD" },
  ], [{
    type: "MULTISCAN_REGISTRATION", status: "CONFIRMED",
    payload: { sources: [{ asset_id: "front" }, { asset_id: "back" }], derived_asset_id: "merged" },
  }]), ["front", "back"]);
});

test("later uploads accept individually calibrated scans within server scale tolerance", () => {
  const assets = [
    { asset_id: "front", source_kind: "SCAN", calibrated: true, scale_mm_per_source_unit: 0.8, scale_reference_id: "measured-a" },
    { asset_id: "back", source_kind: "SCAN", calibrated: true, scale_mm_per_source_unit: 0.8032, scale_reference_id: "measured-b" },
    { asset_id: "conflict", source_kind: "SCAN", calibrated: true, scale_mm_per_source_unit: 0.81, scale_reference_id: "measured-c" },
  ];
  assert.deepEqual(confirmedCommonScanScale(assets, ["front", "back"], "front"), {
    scale_mm_per_source_unit: 0.8, reference_id: "measured-a", source_asset_id: "front",
  });
  assert.equal(confirmedCommonScanScale(assets, ["front", "conflict"], "front"), null);
});

test("malformed API records do not become multiscan reviews, assets or scale evidence", () => {
  assert.deepEqual(listPendingMultiscanReviews([null, {
    type: "MULTISCAN_REGISTRATION", status: "REVIEW_REQUIRED", id: "review",
    payload: { sources: [null, { asset_id: 7, original_name: false }] },
  }]), [{ id: "review", sourceAssetIds: [], sourceNames: [], updatedAt: "" }]);
  assert.equal(confirmedMultiscanCandidateReadiness(null), "NOT_CONFIRMED");
  assert.equal(confirmedCommonScanScale(null, ["scan"], "scan"), null);
  assert.deepEqual(originalScanAssetIds(null, null), []);
});

test("saved multiscan reviews have UI resume, preview and revision-bound confirmation", () => {
  assert.match(studio, /id="wizard-saved-multiscan"/);
  assert.match(studio, /id="wizard-open-multiscan"/);
  assert.doesNotMatch(studio, /multiscan-review\.js/);
  assert.match(app, /from '.\/dist\/app\/saved-multiscan-open-action\.mjs'/);
  assert.match(app, /createSavedMultiscanOpenAction/);
  assert.match(app, /from '.\/dist\/app\/multiscan-review\.mjs'/);
  assert.match(app, /createMultiscanReviewRenderer/);
  assert.match(app, /createMultiscanReviewActions/);
  assert.match(multiscanView, /export function createMultiscanReviewRenderer/);
  assert.match(multiscanOpenAction, /\/projects\/\$\{projectId\}\/multiscan\/\$\{workflowId\}\/preview/);
  assert.match(multiscanOpenAction, /safeRevision\(status\?\.\['revision'\]\)/);
  assert.match(multiscanOpenAction, /if \(!isCurrent\(\)\) return/);
  assert.match(multiscanActions, /expected_revision: review\.revision/);
  assert.match(multiscanAdjustment, /expected_revision: current\.revision/);
  assert.match(app, /listPendingMultiscanReviews\(workflows\)/);
  assert.match(app, /resolveAsset:resolveConfirmedMultiscanAsset/);
  assert.match(multiscanActions, /deps\.resolveAsset\(result, assets\)/);
});

test("uncertain review offers rigid adjustment before explicit confirmation", () => {
  assert.match(studio, /id="wizard-multiscan-adjust-controls"/);
  assert.match(studio, /id="wizard-multiscan-adjust-apply"/);
  assert.match(multiscanView, /needs_user_input/);
  assert.match(multiscanAdjustment, /\/multiscan\/\$\{current\.workflowId\}\/adjust/);
  assert.match(studio, /data-i18n="ui.wizard-multiscan-confirm.confirm.alignment.and.continue"/);
  assert.equal(messages.cs["ui.wizard-multiscan-confirm.confirm.alignment.and.continue"], "Potvrdit zarovnání a pokračovat");
  assert.match(app, /wizard-multiscan-confirm/);
  assert.match(scansRouteSource, /multiscan\/\{workflow_id\}\/adjust/);
  assert.match(mcpSource, /def multiscan_adjust\(/);
});

test("confirmed calibrated mesh continues into candidate creation and shared review", () => {
  assert.match(app, /readiness:confirmedMultiscanCandidateReadiness/);
  assert.match(multiscanActions, /deps\.readiness\(result\)/);
  assert.match(app, /smart-gpu\/reconstruct/);
  assert.match(app, /createCandidateResultController/);
  assert.match(app, /showCandidateResult\(result/);
  assert.match(multiscanActions, /readiness === 'SCALE_REQUIRED'/);
  assert.match(multiscanActions, /alignment\.confirmed\.for\.an\.automatic\.proposal\.upload\.all/);
});

test("Studio app script stays isolated from page-global lexical bindings", () => {
  assert.match(studio, /<script\s+type="module"\s+src="[^"]*app\.js"\s*>/);
});
