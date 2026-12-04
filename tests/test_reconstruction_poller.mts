import assert from "node:assert/strict";
import test from "node:test";
import { createReconstructionJobPoller } from "../web/dist/app/reconstruction-poller.mjs";

function makePoller(responses: unknown[]) {
  const pending = [...responses];
  const rendered: string[] = [];
  let waitCount = 0;
  let current = true;
  const poller = createReconstructionJobPoller({
    fetchJob: async () => pending.shift(),
    currentProjectId: () => "project-1",
    activeJobStates: ["QUEUED", "RUNNING", "PAUSE_REQUESTED", "CANCEL_REQUESTED"],
    renderProgress(job) { rendered.push(job.status); },
    translate: (key, values) => values ? `${key}:${String(values["p1"])}` : key,
    wait: async () => { waitCount += 1; },
  });
  return {
    poller,
    rendered,
    waitCount: () => waitCount,
    setCurrent(value: boolean) { current = value; },
    isCurrent: () => current,
  };
}

test("poller renders active jobs and returns only a completed result", async () => {
  const result = { candidate_id: "candidate-1", revision: 4 };
  const harness = makePoller([
    { status: "QUEUED" },
    { status: "RUNNING", progress: { stage: "scan_loaded" } },
    { status: "COMPLETED", result },
  ]);

  assert.equal(await harness.poller.poll("job-1", "project-1", harness.isCurrent), result);
  assert.deepEqual(harness.rendered, ["QUEUED", "RUNNING", "COMPLETED"]);
  assert.equal(harness.waitCount(), 2);
});

test("poller stops stale responses and terminal paused jobs without another wait", async () => {
  const stale = makePoller([]);
  let resolveResponse!: (value: unknown) => void;
  const response = new Promise<unknown>((resolve) => { resolveResponse = resolve; });
  const poller = createReconstructionJobPoller({
    fetchJob: async () => response,
    currentProjectId: () => "project-1",
    activeJobStates: ["QUEUED", "RUNNING"],
    renderProgress: (job) => { stale.rendered.push(job.status); },
    translate: (key) => key,
    wait: async () => undefined,
  });
  const pending = poller.poll("job-1", "project-1", stale.isCurrent);
  stale.setCurrent(false);
  resolveResponse({ status: "RUNNING" });
  assert.equal(await pending, null);
  assert.deepEqual(stale.rendered, []);

  const paused = makePoller([{ status: "PAUSED" }]);
  assert.equal(await paused.poller.poll("job-1", "project-1", paused.isCurrent), null);
  assert.deepEqual(paused.rendered, ["PAUSED"]);
  assert.equal(paused.waitCount(), 0);
});

test("poller preserves structured failure details and rejects malformed jobs", async () => {
  const failed = makePoller([{ status: "FAILED_TERMINAL", error: { code: "RECONSTRUCTION_FAILED" } }]);
  await assert.rejects(
    failed.poller.poll("job-1", "project-1", failed.isCurrent),
    (error: unknown) => {
      assert.equal((error as Error).message, "RECONSTRUCTION_FAILED");
      assert.deepEqual((error as Error & { data: { detail: unknown } }).data.detail, { code: "RECONSTRUCTION_FAILED" });
      return true;
    },
  );

  const malformed = makePoller([null]);
  await assert.rejects(malformed.poller.poll("job-1", "project-1", malformed.isCurrent), TypeError);
});
