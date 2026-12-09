import assert from "node:assert/strict";
import test from "node:test";
import { createApiClient } from "../web/app/api-client.mts";
import { createStudioStageSynchronizer, studioStepFromStage } from "../web/app/studio-stage-sync.mts";

test("maps only matching, supported backend stage values", () => {
  assert.equal(studioStepFromStage({ stage: "scan", stage_index: 0 }), 1);
  assert.equal(studioStepFromStage({ stage: "clean", stage_index: 1 }), 2);
  assert.equal(studioStepFromStage({ stage: "cad", stage_index: 2 }), 3);
  assert.equal(studioStepFromStage({ stage: "inspect_export", stage_index: 3 }), 4);
  assert.equal(studioStepFromStage({ stage: "cad", stage_index: 1 }), null);
  assert.equal(studioStepFromStage({ stage: "unknown", stage_index: 4 }), null);
  assert.equal(studioStepFromStage(null), null);
});

test("applies a remote stage without echoing it back to the backend", async () => {
  let step = 1;
  const requests: { path: string; method: string; body: unknown }[] = [];
  let sync: ReturnType<typeof createStudioStageSynchronizer>;
  sync = createStudioStageSynchronizer({
    projectId: () => "project-a",
    currentStep: () => step,
    setStep: (next) => { step = next; void sync.localStepChanged(next); },
    isActive: () => true,
    request: async (path, method, body) => {
      requests.push({ path, method, body });
      return { project_id: "project-a", stage: "inspect_export", stage_index: 3, source: "pcvr" };
    },
    onError: () => assert.fail("unexpected stage sync error"),
  });

  await sync.poll();

  assert.equal(step, 4);
  assert.deepEqual(requests.map(({ method }) => method), ["GET"]);
});

test("persists a local stage transition with the desktop source", async () => {
  let step = 1;
  const requests: { path: string; method: string; body: unknown }[] = [];
  const sync = createStudioStageSynchronizer({
    projectId: () => "project/a",
    currentStep: () => step,
    setStep: (next) => { step = next; },
    isActive: () => true,
    request: async (path, method, body) => {
      requests.push({ path, method, body });
      return {};
    },
    onError: () => assert.fail("unexpected stage sync error"),
  });
  step = 3;

  await sync.localStepChanged(step);

  assert.deepEqual(requests, [{
    path: "/projects/project%2Fa/studio/stage",
    method: "POST",
    body: { stage: "cad", stage_index: 2, source: "desktop" },
  }]);
});

test("keeps a recovered job step when no shared stage has been saved", async () => {
  const methods: string[] = [];
  let step = 1;
  const sync = createStudioStageSynchronizer({
    projectId: () => "project-a",
    currentStep: () => step,
    setStep: (next) => { step = next; },
    isActive: () => true,
    request: async (_path, method) => {
      methods.push(method);
      return { project_id: "project-a", stage: "scan", stage_index: 0, source: "initial" };
    },
    onError: () => assert.fail("unexpected stage sync error"),
  });

  sync.hydrateProject(() => {
    step = 3;
    void sync.localStepChanged(step);
  });
  await sync.poll();
  assert.equal(step, 3);
  assert.deepEqual(methods, ["GET"]);
});

test("ignores a stage response after project selection changes", async () => {
  let projectId = "project-a";
  let step = 1;
  let resolveRequest!: (response: unknown) => void;
  const sync = createStudioStageSynchronizer({
    projectId: () => projectId,
    currentStep: () => step,
    setStep: (next) => { step = next; },
    isActive: () => true,
    request: () => new Promise((resolve) => { resolveRequest = resolve; }),
    onError: () => assert.fail("unexpected stage sync error"),
  });

  const poll = sync.poll();
  projectId = "project-b";
  resolveRequest({ project_id: "project-a", stage: "cad", stage_index: 2, source: "pcvr" });
  await poll;

  assert.equal(step, 1);
});

test("ignores a response that does not identify the requested project", async () => {
  let step = 1;
  const sync = createStudioStageSynchronizer({
    projectId: () => "project-a",
    currentStep: () => step,
    setStep: (next) => { step = next; },
    isActive: () => true,
    request: async () => ({ project_id: "project-b", stage: "cad", stage_index: 2, source: "pcvr" }),
    onError: () => assert.fail("unexpected stage sync error"),
  });

  await sync.poll();

  assert.equal(step, 1);
});

for (const method of ["GET", "POST"] as const) {
  test(`ignores a failed ${method} after leaving its project`, async () => {
    let projectId = "project-a";
    let rejectRequest!: (error: Error) => void;
    const errors: unknown[] = [];
    const sync = createStudioStageSynchronizer({
      projectId: () => projectId,
      currentStep: () => 1,
      setStep: () => assert.fail("the old project cannot change the stage"),
      isActive: () => true,
      request: (_path, actualMethod) => {
        assert.equal(actualMethod, method);
        return new Promise((_resolve, reject) => { rejectRequest = reject; });
      },
      onError: (error) => { errors.push(error); },
    });

    const pending = method === "GET" ? sync.poll() : sync.localStepChanged(2);
    await Promise.resolve();
    projectId = "project-b";
    rejectRequest(new Error("old project request failed"));
    await pending;

    assert.deepEqual(errors, []);
  });
}

test("ignores a remote stage received after leaving the workspace", async () => {
  let active = true;
  const appliedSteps: number[] = [];
  let resolveRequest!: (response: unknown) => void;
  const sync = createStudioStageSynchronizer({
    projectId: () => "project-a",
    currentStep: () => 1,
    setStep: (step) => { appliedSteps.push(step); },
    isActive: () => active,
    request: () => new Promise((resolve) => { resolveRequest = resolve; }),
    onError: () => assert.fail("unexpected stage sync error"),
  });

  const pending = sync.poll();
  active = false;
  resolveRequest({ project_id: "project-a", stage: "cad", stage_index: 2 });
  await pending;

  assert.deepEqual(appliedSteps, []);
});

test("serializes a pending-stage retry before a newer local stage", async () => {
  let step = 1;
  const postedStages: number[] = [];
  let resolveRetry!: (value: unknown) => void;
  let resolveLatest!: (value: unknown) => void;
  const sync = createStudioStageSynchronizer({
    projectId: () => "project-a",
    currentStep: () => step,
    setStep: (next) => { step = next; },
    isActive: () => true,
    request: async (_path, method, body) => {
      if (method === "GET") return { project_id: "project-a", stage: "scan", stage_index: 0 };
      const stage = (body as { stage_index: number }).stage_index + 1;
      postedStages.push(stage);
      if (postedStages.length === 1) throw new Error("offline");
      return await new Promise((resolve) => {
        if (postedStages.length === 2) resolveRetry = resolve;
        else resolveLatest = resolve;
      });
    },
    onError: (error) => assert.equal((error as Error).message, "offline"),
  });

  await sync.localStepChanged(2);
  const retry = sync.poll();
  await Promise.resolve();
  const newer = sync.localStepChanged(3);
  await Promise.resolve();

  assert.deepEqual(postedStages, [2, 2]);
  resolveRetry({});
  await retry;
  await Promise.resolve();
  assert.deepEqual(postedStages, [2, 2, 3]);
  resolveLatest({});
  await newer;
});


for (const status of [401, 409, 422, 408, 429, 503]) {
  const retryable = status === 408 || status === 429 || status === 503;
  test(`stage polling after a failed POST with HTTP ${status}`, async () => {
    const methods: (string | undefined)[] = [];
    const errors: unknown[] = [];
    let step = 2;
    const api = createApiClient(async (_input, init) => {
      methods.push(init?.method);
      if (methods.length === 1) return new Response("{}", { status });
      return Response.json({ project_id: "project-a", stage: "cad", stage_index: 2, source: "pcvr" });
    });
    const sync = createStudioStageSynchronizer({
      projectId: () => "project-a",
      currentStep: () => step,
      setStep: (next) => { step = next; },
      isActive: () => true,
      request: api,
      onError: (error) => { errors.push(error); },
    });

    await sync.localStepChanged(step);
    await sync.poll();

    assert.deepEqual(methods, ["POST", retryable ? "POST" : "GET"]);
    assert.equal(step, retryable ? 2 : 3);
    assert.equal(errors.length, 1);
  });
}
