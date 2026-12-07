import assert from "node:assert/strict";
import test from "node:test";
import {
  createCopilotChangeActions,
  type CopilotChangeActionsDependencies,
} from "../web/app/copilot-change-actions.mts";
import type { PendingCopilotChange } from "../web/app/copilot-change-preview.mts";

const pendingProposal = (): PendingCopilotChange => ({
  projectId: "project-a",
  proposalId: "proposal-1",
  proposalSha256: "a".repeat(64),
  proposalRevision: 4,
  candidateId: "candidate-1",
  intent: "increase thickness",
});

function fixture(
  postOverride?: CopilotChangeActionsDependencies["post"],
  getOverride?: CopilotChangeActionsDependencies["get"],
) {
  let pending: PendingCopilotChange | null = pendingProposal();
  let project: { id: string; name: string; revision: number } = { id: "project-a", name: "Project A", revision: 4 };
  const effects: string[] = [];
  const calls: Array<{ path: string; body?: Record<string, unknown> }> = [];
  const elements = new Map<string, { hidden: boolean; disabled: boolean; value: string }>();
  let task: Promise<void> | undefined;
  const dependencies: CopilotChangeActionsDependencies = {
    getPending: () => pending,
    setPending: (next) => { pending = next; },
    currentProjectId: () => project.id,
    projectGeneration: () => 1,
    candidateGeneration: () => 1,
    run: (operation) => { task = operation(); },
    get: getOverride ?? (async (path) => {
      calls.push({ path });
      return { id: "project-a", name: "Project A", revision: 5 };
    }),
    post: postOverride ?? (async (path, body) => {
      calls.push({ path, body });
      return path.endsWith("/confirm")
        ? { revision: 5, candidate_id: "candidate-1" }
        : { revision: 5 };
    }),
    revision: () => 4,
    updateRevision: (revision) => effects.push(`revision:${revision}`),
    readCandidateForReview: async (_projectId, candidateId) => ({ candidate_id: candidateId, revision: 5 }),
    renderCandidate: () => effects.push("render-candidate"),
    setWizardResultCopy: () => effects.push("result-copy"),
    renderWizardDownloads: () => effects.push("downloads"),
    setWizardStep: (step) => effects.push(`step:${step}`),
    loadCandidatePreviews: () => effects.push("previews"),
    refreshCandidates: async () => [{ candidate_id: "candidate-1" }],
    element: (id) => {
      let element = elements.get(id);
      if (!element) {
        element = { hidden: false, disabled: false, value: "candidate-1" };
        elements.set(id, element);
      }
      return element;
    },
    button: (id) => {
      let element = elements.get(id);
      if (!element) {
        element = { hidden: false, disabled: false, value: "candidate-1" };
        elements.set(id, element);
      }
      return element;
    },
    setStaleWarning: (render) => effects.push(`warning:${render()}`),
    selectedCandidateId: () => elements.get("candidate-list")?.value ?? "candidate-1",
    setSelectedCandidateId: (candidateId) => {
      effects.push(`selected:${candidateId}`);
      elements.set("candidate-list", { hidden: false, disabled: false, value: candidateId });
    },
    setCopilotInput: (value) => effects.push(`input:${value}`),
    setProject: (next) => { project = next; },
    setCandidate: (candidate) => effects.push(`candidate:${String(candidate)}`),
    syncProjectVisibility: () => effects.push("visibility"),
    report: (message) => effects.push(typeof message === "function" ? message() : message),
    translate: (key, values) => `${key}:${values?.p1 ?? ""}`,
    sendCopilotMessage: () => { effects.push("send-message"); },
  };
  return {
    actions: createCopilotChangeActions(dependencies), calls, effects, elements,
    getPending: () => pending, getTask: () => task,
  };
}

test("confirm action binds revision and proposal hash, then publishes candidate", async () => {
  const state = fixture();
  state.actions.confirm();
  await state.getTask();

  assert.deepEqual(state.calls[0], {
    path: "/projects/project-a/candidate-changes/proposal-1/confirm",
    body: {
      candidate_id: "candidate-1",
      expected_revision: 4,
      proposal_sha256: "a".repeat(64),
      confirmed: true,
    },
  });
  assert.deepEqual(state.effects.slice(0, 5), ["revision:5", "render-candidate", "result-copy", "downloads", "step:4"]);
  assert.equal(state.getPending(), null);
});

test("rebase waits for a refreshed proposal and matching selected candidate", () => {
  const state = fixture();
  const pending = state.getPending();
  assert.ok(pending);
  pending.stale = true;

  state.actions.rebase();
  assert.equal(state.effects.includes("send-message"), false);

  pending.rebaseReady = true;
  pending.rebaseCandidateId = "candidate-1";
  state.actions.rebase();
  assert.equal(state.effects.includes("send-message"), true);
});

test("stale confirmation disables proposal actions and preserves refresh guidance", async () => {
  const staleError = Object.assign(new Error("revision changed"), {
    data: { detail: { code: "PROJECT_REVISION_CONFLICT" } },
  });
  const state = fixture(async () => { throw staleError; });

  state.actions.confirm();
  await state.getTask();

  assert.equal(state.getPending()?.stale, true);
  assert.equal(state.getPending()?.rebaseReady, false);
  assert.equal(state.elements.get("copilot-change-confirm")?.disabled, true);
  assert.equal(state.elements.get("copilot-change-reject")?.disabled, true);
  assert.equal(state.elements.get("copilot-change-refresh")?.hidden, false);
  assert.ok(state.effects.some((effect) => effect.startsWith("warning:")));
  assert.ok(state.effects.some((effect) => effect.includes("revision changed")));
});

test("confirmation rejects malformed mutation response without accepting a revision", async () => {
  const state = fixture(async () => ({ revision: -1 }));
  state.actions.confirm();
  await state.getTask();
  assert.equal(state.effects.some(effect => effect.startsWith("revision:")), false);
  assert.ok(state.effects.some(effect => effect.includes("Copilot change response is missing required fields")));
});

test("rebase rejects malformed project response before changing active project", async () => {
  const state = fixture(undefined, async () => ({ id: "project-a", revision: 5 }));
  const pending = state.getPending();
  assert.ok(pending);
  pending.stale = true;
  state.actions.refreshForRebase();
  const task = state.getTask();
  assert.ok(task);
  await assert.rejects(task, /Copilot change project response is missing required fields/);
  assert.equal(state.effects.includes("visibility"), false);
});

test("refresh-for-rebase reloads project and waits for a new candidate choice", async () => {
  const state = fixture();
  const pending = state.getPending();
  assert.ok(pending);
  pending.stale = true;

  state.actions.refreshForRebase();
  await state.getTask();

  assert.equal(pending.rebaseReady, true);
  assert.equal(pending.rebaseCandidateId, null);
  assert.equal(state.elements.get("copilot-change-rebase")?.hidden, false);
  assert.equal(state.elements.get("copilot-change-rebase")?.disabled, true);
  assert.ok(state.effects.includes("visibility"));
  assert.ok(state.effects.includes("selected:"));
});
