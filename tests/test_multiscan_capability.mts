import assert from "node:assert/strict";
import test from "node:test";
import { createMultiscanCapabilityChecker, type MultiscanCapabilityState } from "../web/app/multiscan-capability.mts";

function makeState(): MultiscanCapabilityState {
  return {
    project: null,
    cadReconstructionAvailable: null,
    smartReconstructionAvailable: null,
    smartGpuReconstructionAvailable: null,
  };
}

test("records server capabilities and hides supported notices", async () => {
  const state = makeState();
  const notices = new Map([
    ["wizard-multiscan-capability", { hidden: false } as HTMLElement],
    ["wizard-cad-capability", { hidden: false } as HTMLElement],
  ]);
  const reports: string[] = [];
  let availabilityUpdates = 0;
  const check = createMultiscanCapabilityChecker({
    getVersion: async () => ({ capabilities: {
      cad_reconstruction: true,
      smart_reconstruction: true,
      smart_gpu_reconstruction: true,
      multiscan_registration: true,
    } }),
    state,
    element: (id) => notices.get(id) ?? null,
    bindText: () => assert.fail("supported capabilities must not bind warning text"),
    translate: (key) => key,
    report: (render) => reports.push(render()),
    updateWizardRunAvailability: () => { availabilityUpdates += 1; },
  });

  await check();

  assert.deepEqual([
    state.cadReconstructionAvailable,
    state.smartReconstructionAvailable,
    state.smartGpuReconstructionAvailable,
  ], [true, true, true]);
  assert.equal(notices.get("wizard-multiscan-capability")?.hidden, true);
  assert.equal(notices.get("wizard-cad-capability")?.hidden, true);
  assert.equal(reports.length, 1);
  assert.equal(availabilityUpdates, 1);
});

test("shows unavailable capability notices", async () => {
  const state = makeState();
  const notices = new Map([
    ["wizard-multiscan-capability", { hidden: true } as HTMLElement],
    ["wizard-cad-capability", { hidden: true } as HTMLElement],
  ]);
  const boundKeys: string[] = [];
  const reports: string[] = [];
  let availabilityUpdates = 0;
  const check = createMultiscanCapabilityChecker({
    getVersion: async () => ({ capabilities: { cad_reconstruction: false, multiscan_registration: false } }),
    state,
    element: (id) => notices.get(id) ?? null,
    bindText: (element, render) => { boundKeys.push(render()); return element; },
    translate: (key) => key,
    report: (render) => reports.push(render()),
    updateWizardRunAvailability: () => { availabilityUpdates += 1; },
  });

  await check();

  assert.equal(state.cadReconstructionAvailable, false);
  assert.equal(state.smartReconstructionAvailable, false);
  assert.equal(state.smartGpuReconstructionAvailable, false);
  assert.equal(notices.get("wizard-multiscan-capability")?.hidden, false);
  assert.equal(notices.get("wizard-cad-capability")?.hidden, false);
  assert.ok(boundKeys.includes("app.checkMultiscanCapability.model.creation.is.unavailable.you.can.save.and"));
  assert.ok(reports.includes("app.checkMultiscanCapability.the.server.does.not.support.multiple.scan.alignment"));
  assert.equal(availabilityUpdates, 1);
});

test("leaves capabilities unknown when the server request fails", async () => {
  const state = makeState();
  const notices = new Map([
    ["wizard-multiscan-capability", { hidden: true } as HTMLElement],
    ["wizard-cad-capability", { hidden: true } as HTMLElement],
  ]);
  const reports: string[] = [];
  let availabilityUpdates = 0;
  const check = createMultiscanCapabilityChecker({
    getVersion: async () => { throw new Error("offline"); },
    state,
    element: (id) => notices.get(id) ?? null,
    bindText: (element) => element,
    translate: (key) => key,
    report: (render) => reports.push(render()),
    updateWizardRunAvailability: () => { availabilityUpdates += 1; },
  });

  await check();

  assert.deepEqual([
    state.cadReconstructionAvailable,
    state.smartReconstructionAvailable,
    state.smartGpuReconstructionAvailable,
  ], [null, null, null]);
  assert.equal(notices.get("wizard-multiscan-capability")?.hidden, false);
  assert.equal(notices.get("wizard-cad-capability")?.hidden, false);
  assert.equal(availabilityUpdates, 1);
  assert.equal(reports[0], "app.checkMultiscanCapability.multiple.scan.support.could.not.be.verified");
});

test("does not request capabilities when no related notices exist", async () => {
  let requests = 0;
  const check = createMultiscanCapabilityChecker({
    getVersion: async () => { requests += 1; return {}; },
    state: makeState(),
    element: () => null,
    bindText: (element) => element,
    translate: (key) => key,
    report: () => undefined,
    updateWizardRunAvailability: () => undefined,
  });

  await check();

  assert.equal(requests, 0);
});
