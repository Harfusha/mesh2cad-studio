import assert from "node:assert/strict";
import test from "node:test";
import { createCleaningWorkflowRestorer, type CleaningWorkflowRestorerDependencies } from "../web/app/cleaning-workflow-restorer.mts";
import type { CleaningWorkflowRestorePlan } from "../web/app/cleaning-workflow-loader.mts";

function harness(plan: CleaningWorkflowRestorePlan, overrides: Partial<CleaningWorkflowRestorerDependencies> = {}) {
  const events: string[] = [];
  const state = { projectId: plan.projectId, generation: 3 };
  const dependencies: CleaningWorkflowRestorerDependencies = {
    loadPlan: async () => plan,
    projectMatches: projectId => state.projectId === projectId,
    generation: () => state.generation,
    selectAsset: () => { events.push("select"); },
    resetRegions: () => { state.generation += 1; events.push("reset"); },
    showAssetStatistics: () => events.push("statistics"),
    setCleaningMode: mode => events.push(`mode:${mode}`),
    setFixtureAssets: () => events.push("fixture-assets"),
    setSymmetryMode: mode => events.push(`symmetry:${mode}`),
    setAxisGizmo: gizmo => events.push(`gizmo:${gizmo}`),
    cleaningModeChanged: () => events.push("mode-changed"),
    restoreManualCut: () => events.push("manual-cut"),
    restoreManualRegions: () => events.push("manual-regions"),
    setOutlierParameters: () => events.push("outlier-parameters"),
    loadPreview: async () => { events.push("preview"); return true; },
    previewUnavailableError: () => new Error("PREVIEW_UNAVAILABLE"),
    setExclusions: () => events.push("exclusions"),
    showRechecking: () => events.push("rechecking"),
    resume: async (_projectId, _workflowId, revision) => { events.push(`resume:${revision}`); return { status: "NEEDS_REVIEW", revision: 6 }; },
    mergeResume: resumed => resumed as Record<string, unknown>,
    updateRevision: revision => events.push(`revision:${String(revision)}`),
    clearReviewConfirmation: () => events.push("clear-confirmation"),
    appendPreviewUnavailable: () => events.push("preview-unavailable"),
    renderReview: result => events.push(`render:${String(result["kind"])}`),
    updateManualCutGizmo: () => events.push("update-gizmo"),
    revision: () => 5,
    ...overrides,
  };
  return { events, state, restore: createCleaningWorkflowRestorer(dependencies) };
}

function plan(kind: CleaningWorkflowRestorePlan["kind"], payload: Record<string, unknown> = {}): CleaningWorkflowRestorePlan {
  return {
    projectId: "project-a", kind, payload: { asset_id: "asset-a", excluded_regions: [], ...payload },
    stored: { status: "NEEDS_REVIEW", revision: 5 },
    asset: { asset_id: "asset-a", original_name: "scan.ply", calibrated: false },
  };
}

test("restores outlier parameters and renders without resuming workflow", async () => {
  const subject = harness(plan("STATISTICAL_OUTLIER_REMOVAL", { nb_neighbors: 14, std_ratio: 1.5 }));
  await subject.restore("workflow-a");
  assert.ok(subject.events.includes("outlier-parameters"));
  assert.ok(subject.events.includes("render:STATISTICAL_OUTLIER_REMOVAL"));
  assert.ok(!subject.events.some(event => event.startsWith("resume:")));
});

test("resumes manual cut at current revision and restores its gizmo", async () => {
  const subject = harness(plan("MANUAL_FIXTURE_CUT"));
  await subject.restore("workflow-a");
  assert.ok(subject.events.includes("manual-cut"));
  assert.ok(subject.events.includes("resume:5"));
  assert.ok(subject.events.includes("preview"));
  assert.ok(subject.events.includes("render:MANUAL_FIXTURE_CUT"));
  assert.ok(subject.events.includes("update-gizmo"));
});

test("failed resumed preview clears acceptance controls and reports unavailable preview", async () => {
  const subject = harness(plan("MIRROR_PLANE"), { loadPreview: async () => false });
  await subject.restore("workflow-a");
  assert.ok(subject.events.includes("clear-confirmation"));
  assert.ok(subject.events.includes("preview-unavailable"));
  assert.ok(!subject.events.some(event => event.startsWith("render:")));
});

test("ignores resume results after project changes", async () => {
  const subject = harness(plan("MIRROR_PLANE"), {
    resume: async () => { subjectState.projectId = "project-b"; return { status: "NEEDS_REVIEW", revision: 6 }; },
  });
  const subjectState = subject.state;
  await subject.restore("workflow-a");
  assert.ok(!subject.events.includes("preview"));
  assert.ok(!subject.events.some(event => event.startsWith("render:")));
});
