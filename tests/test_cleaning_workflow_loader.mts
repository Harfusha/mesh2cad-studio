import assert from "node:assert/strict";
import test from "node:test";
import { createCleaningWorkflowLoader } from "../web/dist/app/cleaning-workflow-loader.mjs";
import type { CleaningWorkflowAsset, CleaningWorkflowLoaderDependencies } from "../web/app/cleaning-workflow-loader.mts";

function harness(overrides: Partial<CleaningWorkflowLoaderDependencies> = {}) {
  const events: string[] = [];
  const state = { projectId: "project-a" as string | undefined, generation: 4 };
  const asset: CleaningWorkflowAsset = { asset_id: "asset-a", original_name: "scan.ply", calibrated: false };
  const dependencies: CleaningWorkflowLoaderDependencies = {
    projectId: () => state.projectId,
    generation: () => state.generation,
    invalidateReview: () => { state.generation += 1; events.push("invalidate"); },
    clearExclusions: () => events.push("clear-exclusions"),
    readWorkflow: async () => ({ status: "NEEDS_REVIEW", revision: 3, proposal: { kind: "MIRROR_PLANE", asset_id: "asset-a" } }),
    refreshAssets: async () => { events.push("assets"); return [asset]; },
    isOriginalRawAsset: () => true,
    localizedError: render => new Error(render()),
    translate: key => key,
    ...overrides,
  };
  return { events, state, asset, load: createCleaningWorkflowLoader(dependencies) };
}

test("loads only supported workflow after current project and asset checks", async () => {
  const subject = harness();
  const result = await subject.load("workflow-a");
  assert.equal(result?.projectId, "project-a");
  assert.equal(result?.kind, "MIRROR_PLANE");
  assert.equal(result?.asset, subject.asset);
  assert.deepEqual(subject.events, ["invalidate", "clear-exclusions", "assets"]);
});

test("does not refresh assets after project changes while reading workflow", async () => {
  let refreshed = false;
  const subject = harness({
    readWorkflow: async () => { subjectState.projectId = "project-b"; return {}; },
    refreshAssets: async () => { refreshed = true; return []; },
  });
  const subjectState = subject.state;
  assert.equal(await subject.load("workflow-a"), null);
  assert.equal(refreshed, false);
});

test("rejects candidates and manual regions from derived assets", async () => {
  const candidate = harness({ readWorkflow: async () => ({ proposal: { kind: "MIRROR_PLANE", candidate_id: "candidate-a", asset_id: "asset-a" } }) });
  await assert.rejects(candidate.load("workflow-a"), /this.proposal.can.no.longer.be.opened/i);

  const derived = harness({
    readWorkflow: async () => ({ proposal: { kind: "MANUAL_FIXTURE_REGION", asset_id: "asset-a" } }),
    isOriginalRawAsset: () => false,
  });
  await assert.rejects(derived.load("workflow-a"), /regions.can.only.be.edited/i);
});

test("rejects malformed exclusion geometry before loading the source asset", async () => {
  const subject = harness({
    readWorkflow: async () => ({
      proposal: { kind: "MIRROR_PLANE", asset_id: "asset-a", excluded_regions: [{ center: [1, Number.NaN, 3], radius: 2 }] },
    }),
  });
  await assert.rejects(subject.load("workflow-a"), /this.proposal.can.no.longer.be.opened/i);
  assert.deepEqual(subject.events, ["invalidate", "clear-exclusions"]);
});
