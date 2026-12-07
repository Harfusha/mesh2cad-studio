import assert from "node:assert/strict";
import test from "node:test";
import { applyCopilotResponse, parseCopilotResponse, type CopilotResponse, type CopilotResponseDependencies } from "../web/app/copilot-message-actions.mts";

function makeDependencies(overrides: Partial<CopilotResponseDependencies> = {}) {
  const calls: string[] = [];
  const state = { revision: 4 };
  const dependencies: CopilotResponseDependencies = {
    projectId: "project-a",
    revision: () => state.revision,
    current: () => true,
    currentCandidate: () => ({ candidate_id: "candidate-old", revision: 5, label: "keep" }),
    setCandidate: value => calls.push(`candidate:${value.candidate_id}:${String(value["label"])}`),
    api: async path => { calls.push(`api:${path}`); return { status: "READY" }; },
    readCandidateForReview: async (_projectId, candidateId) => {
      calls.push(`read:${candidateId}`);
      return { candidate_id: candidateId, revision: 6, label: "keep" };
    },
    updateRevision: value => { state.revision = Number(value); calls.push(`revision:${String(value)}`); },
    showChangePreview: (_preview, message) => calls.push(`preview:${message}`),
    loadModelPreview: async (_projectId, candidateId) => { calls.push(`model:${candidateId}`); },
    renderWizardDownloads: value => calls.push(`downloads:${String(value.candidate_id)}`),
    setVolume: value => calls.push(`volume:${value}`),
    refreshCandidates: async () => [{ candidate_id: "candidate-new" }],
    setSelectedCandidateId: value => calls.push(`selected:${value}`),
    report: key => calls.push(`report:${key}`),
    ...overrides,
  };
  return { calls, dependencies };
}

test("Copilot proposal loads current preview and advances revision", async () => {
  const { calls, dependencies } = makeDependencies();
  const response: CopilotResponse = {
    action: "PROPOSAL", proposal_id: "proposal-1", proposal_revision: 5,
  };
  await applyCopilotResponse(response, "increase wall thickness", dependencies);
  assert.deepEqual(calls, [
    "revision:5",
    "api:/projects/project-a/candidate-changes/proposal-1?expected_revision=5",
    "preview:increase wall thickness",
    "report:app.sendCopilotMessage.change.proposal.ready.for.review.a.candidate.is",
  ]);
});

test("Copilot response parser rejects malformed API payloads", () => {
  assert.throws(() => parseCopilotResponse(null), /invalid response/i);
  assert.throws(() => parseCopilotResponse({ action: 1 }), /invalid response/i);
  assert.equal(parseCopilotResponse({ action: "CONSULTATION", reply: "help" }).reply, "help");
});

test("Copilot model update refreshes preview, downloads and selection", async () => {
  const { calls, dependencies } = makeDependencies();
  const response: CopilotResponse = {
    action: "MODEL_UPDATED", candidate_id: "candidate-new", revision: 6,
    artifacts: { step: "candidate.step" }, validation: { volume_mm3: 12.6 },
  };
  await applyCopilotResponse(response, "update model", dependencies);
  assert.deepEqual(calls, [
    "revision:6", "read:candidate-new", "candidate:candidate-new:keep", "model:candidate-new", "downloads:candidate-new", "volume:12.6",
    "selected:candidate-new", "report:app.sendCopilotMessage.the.ai.assistant.updated.the.cad.model.to",
  ]);
});

test("stale Copilot response does not render after project changes", async () => {
  const { calls, dependencies } = makeDependencies({ current: () => false });
  await applyCopilotResponse({ action: "CONSULTATION" }, "help", dependencies);
  assert.deepEqual(calls, []);
});

test("Copilot proposal preview is discarded if project changes during the request", async () => {
  let current = true;
  const { calls, dependencies } = makeDependencies({
    current: () => current,
    api: async path => { calls.push(`api:${path}`); current = false; return { status: "READY" }; },
  });
  await applyCopilotResponse({ action: "PROPOSAL", proposal_id: "proposal-1", proposal_revision: 5 }, "edit", dependencies);
  assert.deepEqual(calls, [
    "revision:5",
    "api:/projects/project-a/candidate-changes/proposal-1?expected_revision=5",
  ]);
});
